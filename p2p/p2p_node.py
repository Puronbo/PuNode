import asyncio
import json
import hashlib
import logging
import ssl
import time
from typing import Optional, Tuple, Callable, Awaitable
from collections import OrderedDict, defaultdict
from random import sample

import config
from config import (
    PEX_COUNT, REFRESH_INTERVAL, STALE_AFTER, BLACKLIST_TTL_BLOCKS,
    COMMIT_CACHE_TTL, SLASH_CORROBORATION_K, MAX_CONCURRENT_CONNS,
    RATE_LIMIT_PER_SEC, CORROBORATION_WINDOW, MAX_ENVELOPE_BYTES,
    LRU_CAPACITY,
    SEEN_HASHES_CAPACITY, SEEN_MSG_IDS_CAPACITY,
    STREAM_READ_TIMEOUT, SEND_CONNECT_TIMEOUT, SEND_DRAIN_TIMEOUT,
    SEND_AND_RECV_TIMEOUT, SEND_RECV_CONNECT_TIMEOUT, SEND_RECV_DRAIN_TIMEOUT,
    RETRY_BACKOFF_SECONDS, SEND_RETRIES, SEND_RECV_RETRIES,
    STORAGE_ROUTING_TABLE_FILE,
    RELAY_HEARTBEAT_INTERVAL,
)
from .routing import GeodesicTable
from .crypto import NodeKey, create_tls_context
from .protocol import MessageEnvelope, MessageType
from .bloom import CoordinateBloomFilter

logger = logging.getLogger("P2PNode")


class LRUSet:
    def __init__(self, maxsize: int = 100000):
        self._map = OrderedDict()
        self._maxsize = maxsize

    def add(self, item: str):
        if item in self._map:
            self._map.move_to_end(item)
            return
        self._map[item] = None
        if len(self._map) > self._maxsize:
            self._map.popitem(last=False)

    def __contains__(self, item: str) -> bool:
        return item in self._map


_NO_TLS = object()

class P2PNode:
    def __init__(self, host: str, port: int, key: Optional[NodeKey] = None,
                 server_tls_ctx=_NO_TLS, client_tls_ctx=_NO_TLS):
        self.host = host
        self.port = port
        self.key = key if key is not None else NodeKey.load_or_create()
        self.node_id = self.key.node_id
        # Landmark: deterministic hyperbolic coordinate derived from node ID
        from core.crease_embed import CreaseEmbed
        self._landmark = CreaseEmbed().embed(str(self.node_id))
        self.routing_table = GeodesicTable(self.node_id, self._landmark, max_peers=160)
        if server_tls_ctx is _NO_TLS:
            server_tls_ctx = create_tls_context(server_side=True, common_name=str(self.node_id))
        if client_tls_ctx is _NO_TLS:
            client_tls_ctx = create_tls_context(server_side=False)
        self.server_tls_ctx = server_tls_ctx
        self.client_tls_ctx = client_tls_ctx
        self.seen_hashes: LRUSet = LRUSet(maxsize=SEEN_HASHES_CAPACITY)
        self.seen_msg_ids: LRUSet = LRUSet(maxsize=SEEN_MSG_IDS_CAPACITY)
        self.blacklist: dict[int, int] = {}  # node_id -> expiry_block_height
        self.commit_cache: dict[str, tuple] = {}  # request_id -> (consensus_vector, block_hash, timestamp)
        self.corroborations: dict[int, dict[int, float]] = {}  # accused_id -> {accuser_id: timestamp}
        self._handlers: dict[int, Callable] = {}
        self._last_seen: dict[int, float] = {}
        self._msg_seq = 0
        self._height = 1
        # Content dedup — Bloom filter of seen embedding coordinates
        self.coord_bloom = CoordinateBloomFilter()
        self._peer_bloom: dict[int, CoordinateBloomFilter] = {}

        # DOS protection
        self._concurrent_conns = 0
        self._peer_rate: dict[int, tuple[float, int]] = {}  # peer_id -> (window_start, count)
        self._last_heartbeat = 0.0

    @property
    def height(self) -> int:
        return self._height

    @height.setter
    def height(self, value: int):
        self._height = value

    def is_blacklisted(self, node_id: int) -> bool:
        entry = self.blacklist.get(node_id)
        if entry is None:
            return False
        if self.height >= entry:
            del self.blacklist[node_id]
            return False
        return True

    def prune_commit_cache(self):
        now = time.time()
        stale = [rid for rid, (_vec, _bh, ts) in self.commit_cache.items()
                 if now - ts > COMMIT_CACHE_TTL]
        for rid in stale:
            del self.commit_cache[rid]
        if stale:
            logger.debug(f"Pruned {len(stale)} stale commit cache entries")

    def prune_corroborations(self):
        now = time.time()
        for accused_id in list(self.corroborations.keys()):
            accusers = self.corroborations[accused_id]
            stale_accusers = [aid for aid, ts in accusers.items()
                              if now - ts > CORROBORATION_WINDOW]
            for aid in stale_accusers:
                del accusers[aid]
            if not accusers:
                del self.corroborations[accused_id]

    def _prune_peer_rates(self):
        now = time.time()
        stale = [pid for pid, (ws, _) in self._peer_rate.items()
                 if now - ws > 2.0]
        for pid in stale:
            del self._peer_rate[pid]

    def next_seq(self) -> int:
        self._msg_seq += 1
        return self._msg_seq

    def make_env(self, msg_type: int, payload, seq: Optional[int] = None) -> MessageEnvelope:
        env = MessageEnvelope(
            type=msg_type,
            sender_id=self.node_id,
            sender_addr=[self.host, self.port],
            payload=payload,
            seq=seq if seq is not None else self.next_seq(),
        )
        env.seal(self.key)
        return env

    def register_handler(self, msg_type: int, handler: Callable[[MessageEnvelope], Awaitable[None]]):
        self._handlers[msg_type] = handler

    def _touch_peer(self, peer_id: int):
        self._last_seen[peer_id] = time.time()

    def save_routing(self):
        data = self.routing_table.serialize()
        with open(STORAGE_ROUTING_TABLE_FILE, "w") as f:
            json.dump(data, f)

    def load_routing(self):
        try:
            with open(STORAGE_ROUTING_TABLE_FILE) as f:
                data = json.load(f)
            if not isinstance(data, list):
                logger.warning("Invalid routing table format")
                return
            self.routing_table.deserialize(data)
            if data and len(data[0]) == 3:
                for pid, addr, _lm in data:
                    self._touch_peer(pid)
            else:
                for pid, addr in data:
                    self._touch_peer(pid)
            logger.info(f"Loaded {len(data)} peers from routing table")
        except (FileNotFoundError, json.JSONDecodeError):
            pass

    def seed_peer(self, peer_id: int, address: Tuple[str, int], landmark: Optional[list] = None):
        if self.routing_table.add_peer(peer_id, address, landmark=landmark):
            self._touch_peer(peer_id)
            logger.info(f"Seeded peer {peer_id} at {address}")

    def _discover_sender(self, env: MessageEnvelope):
        if env.sender_id and env.sender_addr:
            addr = tuple(env.sender_addr)
            payload = env.payload or {}
            lm = payload.get("landmark") or payload.get("bloom_landmark")
            if self.routing_table.add_peer(env.sender_id, addr, landmark=lm):
                self._touch_peer(env.sender_id)

    def _update_peer_bloom(self, env: MessageEnvelope):
        bloom_data = env.payload.get("bloom") if env.payload else None
        if bloom_data and isinstance(bloom_data, dict):
            try:
                self._peer_bloom[env.sender_id] = CoordinateBloomFilter.deserialize(bloom_data)
            except Exception:
                pass

    def _coord_from_env(self, env: MessageEnvelope) -> Optional[list]:
        """Extract an embedding coordinate from a message, if present."""
        if env.type == MessageType.INFERENCE_RESULT or env.type == MessageType.INFERENCE_COMMIT:
            out = env.payload.get("output") if env.type == MessageType.INFERENCE_RESULT else env.payload.get("consensus")
            if isinstance(out, list) and len(out) == 48:
                return out
        elif env.type == MessageType.BLOCK:
            from consensus.block import Block
            try:
                b = Block.from_dict(env.payload)
                # Use block hash as a content coordinate proxy
                return [float(int(b.block_hash[:8], 16)) / 2**32] * 48
            except Exception:
                pass
        return None

    def _peers_for_pex(self) -> list:
        all_peers = self.routing_table.all_peers()
        sampled = all_peers if len(all_peers) <= PEX_COUNT else sample(all_peers, PEX_COUNT)
        return [(pid, list(addr), lm) for pid, addr, lm in sampled]

    async def stream_handler(self, reader, writer):
        # Connection cap
        if self._concurrent_conns >= MAX_CONCURRENT_CONNS:
            writer.close()
            await writer.wait_closed()
            return
        self._concurrent_conns += 1
        try:
            data = await asyncio.wait_for(reader.readline(), timeout=STREAM_READ_TIMEOUT)
        except asyncio.TimeoutError:
            writer.close()
            await writer.wait_closed()
            self._concurrent_conns -= 1
            return

        # Max inbound message size
        if len(data) > MAX_ENVELOPE_BYTES:
            writer.close()
            await writer.wait_closed()
            self._concurrent_conns -= 1
            return

        try:
            env = MessageEnvelope.decode(data)
        except (json.JSONDecodeError, UnicodeDecodeError, TypeError, KeyError, ValueError):
            writer.close()
            await writer.wait_closed()
            self._concurrent_conns -= 1
            return

        # Verify envelope signature
        if not env.verify():
            logger.warning(f"Dropping message from {env.sender_id}: invalid signature")
            writer.close()
            await writer.wait_closed()
            self._concurrent_conns -= 1
            return

        # Inline pong for ping handshake (needs response on same connection)
        if env.type == MessageType.HANDSHAKE and env.payload and env.payload.get("ping"):
            self._update_peer_bloom(env)
            pong = self.make_env(MessageType.HANDSHAKE, {
                "pong": True, "height": self.height, "peers": self._peers_for_pex(),
                "bloom": self.coord_bloom.serialize(),
                "landmark": self._landmark})
            writer.write(pong.encode())
            await writer.drain()
            writer.close()
            await writer.wait_closed()
            self._concurrent_conns -= 1
            self._discover_sender(env)
            return

        writer.close()
        await writer.wait_closed()
        self._concurrent_conns -= 1

        # Per-peer rate limiting
        now = time.time()
        ws, count = self._peer_rate.get(env.sender_id, (now, 0))
        if now - ws > 1.0:
            ws, count = now, 0
        count += 1
        if count > RATE_LIMIT_PER_SEC:
            return
        self._peer_rate[env.sender_id] = (ws, count)

        self._discover_sender(env)

        # Local blacklist — skip senders we've verified as malicious.
        # FRAUD_PROOF messages are exempt: evidence is self-contained and
        # independently reproducible, so we verify it regardless of who
        # delivered it (see handle_fraud_proof).
        if env.type != MessageType.FRAUD_PROOF and self.is_blacklisted(env.sender_id):
            logger.warning(f"Dropping from blacklisted node {env.sender_id}")
            return

        # Envelope-level dedup
        msg_key = f"{env.sender_id}:{env.seq}"
        if msg_key in self.seen_msg_ids:
            return
        self.seen_msg_ids.add(msg_key)

        # Content-level dedup — Bloom filter on embedding coordinates
        coord = self._coord_from_env(env)
        if coord is not None and self.coord_bloom.check(coord):
            logger.debug(f"Dropped duplicate coordinate from {env.sender_id}")
            return
        if coord is not None:
            self.coord_bloom.add(coord)

        # Log unhandled message types
        handler = self._handlers.get(env.type)
        if handler:
            try:
                await handler(env)
            except Exception as e:
                logger.error(f"Handler error for type {env.type}: {e}")
        else:
            logger.debug(f"Unhandled message type {env.type} from {env.sender_id}")

    def _connect_args(self):
        return {} if self.client_tls_ctx is None else {"ssl": self.client_tls_ctx}

    async def send_msg(self, env: MessageEnvelope, target_addr: Tuple[str, int]) -> bool:
        for attempt in range(SEND_RETRIES):
            try:
                reader, writer = await asyncio.wait_for(
                    asyncio.open_connection(*target_addr, **self._connect_args()), timeout=SEND_CONNECT_TIMEOUT
                )
                writer.write(env.encode())
                await asyncio.wait_for(writer.drain(), timeout=SEND_DRAIN_TIMEOUT)
                writer.close()
                await writer.wait_closed()
                return True
            except (asyncio.TimeoutError, ConnectionRefusedError, OSError):
                if attempt < SEND_RETRIES - 1:
                    await asyncio.sleep(RETRY_BACKOFF_SECONDS * (attempt + 1))
                continue
        return False

    async def send_and_recv(self, env: MessageEnvelope, target_addr: Tuple[str, int], timeout: float = SEND_AND_RECV_TIMEOUT) -> Optional[MessageEnvelope]:
        for attempt in range(SEND_RECV_RETRIES):
            try:
                reader, writer = await asyncio.wait_for(
                    asyncio.open_connection(*target_addr, **self._connect_args()), timeout=SEND_RECV_CONNECT_TIMEOUT
                )
                writer.write(env.encode())
                await asyncio.wait_for(writer.drain(), timeout=SEND_RECV_DRAIN_TIMEOUT)
                data = await asyncio.wait_for(reader.readline(), timeout=timeout)
                writer.close()
                await writer.wait_closed()
                resp = MessageEnvelope.decode(data)
                if resp.verify():
                    return resp
                logger.warning(f"Response from {target_addr} failed signature check")
                return None
            except (asyncio.TimeoutError, ConnectionRefusedError, OSError):
                if attempt < SEND_RECV_RETRIES - 1:
                    await asyncio.sleep(RETRY_BACKOFF_SECONDS * (attempt + 1))
                continue
            except Exception:
                return None
        return None

    async def broadcast(self, env: MessageEnvelope):
        all_peers = self.routing_table.all_peers()
        if not all_peers:
            return

        coord = self._coord_from_env(env)
        if coord is not None:
            # Geodesic routing: forward only to peers near this coordinate
            candidates = self.routing_table.nearest(coord, k=PEX_COUNT)
        else:
            # Non-coordinate message: limit to a random subset
            candidates = all_peers if len(all_peers) <= PEX_COUNT else sample(all_peers, PEX_COUNT)

        targets = []
        for entry in candidates:
            peer_id, addr = entry[0], entry[1]
            if coord is not None and peer_id in self._peer_bloom:
                if self._peer_bloom[peer_id].check(coord):
                    continue  # Peer already has this coordinate
            targets.append((peer_id, addr))

        if not targets:
            return

        results = await asyncio.gather(*[
            self.send_msg(env, addr) for peer_id, addr in targets
        ], return_exceptions=True)

        for (peer_id, addr), ok in zip(targets, results):
            if ok is not True:
                self.routing_table.evict(peer_id)

    async def ping_peer(self, addr: Tuple[str, int], peer_id_hint: int = 0) -> Optional[int]:
        env = self.make_env(MessageType.HANDSHAKE, {
            "ping": True,
            "height": self.height,
            "peers": self._peers_for_pex(),
            "bloom": self.coord_bloom.serialize(),
            "landmark": self._landmark,
        })
        resp = await self.send_and_recv(env, addr)
        if resp is None:
            return None
        if resp.type == MessageType.HANDSHAKE and resp.payload and resp.payload.get("pong"):
            rid = resp.sender_id
            self._touch_peer(rid)
            self._update_peer_bloom(resp)
            self.routing_table.add_peer(rid, addr)
            for p in resp.payload.get("peers", []):
                if isinstance(p, (list, tuple)) and len(p) >= 2:
                    lm = p[2] if len(p) >= 3 else None
                    self.routing_table.add_peer(p[0], tuple(p[1]), landmark=lm)
                    self._touch_peer(p[0])
            return rid
        return None

    async def refresh_loop(self):
        while True:
            await asyncio.sleep(REFRESH_INTERVAL)
            self.prune_commit_cache()
            self.prune_corroborations()
            self._prune_peer_rates()
            self.save_routing()
            now = time.time()
            stale = [(pid, addr) for pid, addr, _lm in self.routing_table.all_peers()
                     if now - self._last_seen.get(pid, 0) > STALE_AFTER]
            for pid, addr in stale:
                rid = await self.ping_peer(addr, pid)
                if rid is None:
                    self.routing_table.evict(pid)
                    logger.info(f"Evicted stale peer {pid}")
            if not stale:
                peers = self.routing_table.all_peers()
                if peers:
                    pid, addr, _lm = peers[0]
                    await self.ping_peer(addr, pid)
            # Relay heartbeat broadcast
            if now - self._last_heartbeat > RELAY_HEARTBEAT_INTERVAL:
                self._last_heartbeat = now
                hb = self.make_env(MessageType.RELAY_HEARTBEAT, {
                    "landmark": self._landmark,
                    "timestamp": now,
                })
                await self.broadcast(hb)

