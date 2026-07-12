import argparse
import asyncio
import sys
import logging
import os
import signal
import time
import hashlib
import uuid
import numpy as np

import config
from config import (
    CHAIN_FILE as _CHAIN_FILE, QUORUM, GENESIS_SUPPLY,
    TARGET_RHO, FIREWALL_THRESHOLD,
    MAX_BLOCK_TXS, CLIENT_READ_TIMEOUT, CLIENT_CONNECT_TIMEOUT,
    CLIENT_DRAIN_TIMEOUT, CLIENT_RESULT_WAIT_TIMEOUT,
    STATUS_READ_TIMEOUT, STATUS_CONNECT_TIMEOUT, STATUS_DRAIN_TIMEOUT,
    STATUS_RESPONSE_WAIT_TIMEOUT, INFERENCE_STALE_SECONDS,
    MINING_LOOP_INTERVAL, INFERENCE_LOOP_INTERVAL, GENESIS_TARGET_RHO,
    STORAGE_TLS_CERT_FILE,
)
from core.pipeline import IngressPipeline
from core.engine import HyperbolicEngine
from core.crease_embed import CreaseEmbed
from embedding import SemanticEmbedder
from config import EMBEDDING_MODE, EMBEDDING_MODEL_NAME
from handlers.ingress import IngressHandler
from handlers.semantic import SemanticHandler
from core.models import UnifiedPacket
from core.config_manager import ConfigManager
from p2p.p2p_node import P2PNode
from p2p.protocol import MessageEnvelope, MessageType
from consensus.chain import Chain
from consensus.miner import CreaseMiner
from inference.protocol import InferenceRequest, InferenceResult, InferenceCommit
from inference.aggregator import InferenceAggregator
from inference.handler import InferenceHandler
from handlers.fraud import handle_fraud_proof
from ledger.state import State, StagingState
from ledger.tx import Transaction, validate_tx, apply_tx
from ledger.mempool import Mempool

logging.basicConfig(level=logging.INFO, format="[%(asctime)s] [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("Orchestrator")

CHAIN_FILE = _CHAIN_FILE


def _tx_hash(tx: Transaction) -> str:
    import hashlib
    return hashlib.sha256(tx.signable()).hexdigest()


async def handle_tx(node, state, mempool, env):
    tx = Transaction.from_dict(env.payload)
    # Verify TX signature against envelope pubkey
    if not tx.verify_signature(env.pubkey):
        logger.warning(f"TX signature verification failed for sender {tx.sender}")
        return
    # Verify sender matches envelope pubkey
    from p2p.crypto import make_node_id
    sender_id = make_node_id(bytes.fromhex(env.pubkey))
    if sender_id != tx.sender:
        logger.warning(f"TX sender mismatch: envelope={sender_id}, tx={tx.sender}")
        return
    # TX-hash dedup (same TX arriving via gossip from different peers)
    th = _tx_hash(tx)
    seen_key = f"tx:{th}"
    if hasattr(node, "seen_msg_ids") and seen_key in node.seen_msg_ids:
        return
    if hasattr(node, "seen_msg_ids"):
        node.seen_msg_ids.add(seen_key)
    # Derive effective nonce from committed state + mempool contents
    staged = StagingState(state)
    for tx_data in mempool.all():
        pending = Transaction.from_dict(tx_data)
        if pending.sender == tx.sender:
            staged.apply_delta(pending.sender, nonce_delta=1)
    valid, reason = validate_tx(tx, staged)
    if not valid:
        logger.warning(f"TX rejected: {reason}")
        return
    mempool.push(th, tx.serialize())
    logger.info(f"TX queued: type={tx.type} sender={tx.sender} amount={tx.amount}")
    # Gossip: relay this TX to peers so they can validate and queue it too
    if hasattr(node, "broadcast"):
        await node.broadcast(env)


async def handle_gossip(node, pipeline, embedder, env):
    content = env.payload.get("raw_content") if isinstance(env.payload, dict) else env.payload
    if not content:
        return
    h = hashlib.sha256(content.encode()).hexdigest()
    if h in node.seen_hashes:
        return
    node.seen_hashes.add(h)
    vector = embedder.embed(content)
    packet = UnifiedPacket(raw_content=content, vector=vector)
    await pipeline.run(packet)
    if packet.is_valid:
        await node.broadcast(env)


async def handle_block(node, chain, embedder, env, state, mempool):
    block_data = env.payload
    if not block_data:
        return
    from consensus.block import Block
    block = Block.from_dict(block_data)
    if chain.has_block(block.block_hash):
        return
    # Try to add to canonical chain (validates header + TXs)
    if chain.add_block(block, state, replay_txs=True, mempool=mempool):
        chain.save(CHAIN_FILE)
        state.checkpoint()
        node.height = chain.height
        await node.broadcast(env)
    elif chain.has_block(block.block_hash) and chain.try_reorg(state, mempool):
        # Block was stored in pool as orphan, and a reorg was triggered
        chain.save(CHAIN_FILE)
        state.checkpoint()
        node.height = chain.height
        await node.broadcast(env)


async def handle_sync_request(node, chain, env):
    payload = env.payload or {}
    from_index = payload.get("from_index", 0)
    blocks = [chain.blocks[h].serialize() for h in sorted(chain.blocks) if h >= from_index]
    resp = node.make_env(MessageType.SYNC_RESPONSE, {"blocks": blocks, "height": chain.height})
    addr = tuple(env.sender_addr)
    await node.send_msg(resp, addr)


async def handle_sync_response(node, chain, embedder, env, state, mempool):
    payload = env.payload or {}
    blocks_data = payload.get("blocks", [])
    from consensus.block import Block
    added = 0
    for bd in blocks_data:
        block = Block.from_dict(bd)
        if not chain.has_block(block.block_hash):
            if chain.add_block(block, state, replay_txs=True, mempool=mempool):
                added += 1
                node.height = chain.height
    if added:
        chain.save(CHAIN_FILE)
        state.checkpoint()
    elif chain.try_reorg(state, mempool):
        chain.save(CHAIN_FILE)
        state.checkpoint()
        node.height = chain.height


async def handle_handshake(node, env):
    if env.payload and env.payload.get("ping"):
        pong = node.make_env(MessageType.HANDSHAKE, {"pong": True, "height": node.height, "peers": node._peers_for_pex()})
        addr = tuple(env.sender_addr)
        await node.send_msg(pong, addr)
        for p in env.payload.get("peers", []):
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                lm = p[2] if len(p) >= 3 else None
                node.routing_table.add_peer(p[0], tuple(p[1]), landmark=lm)
                node._touch_peer(p[0])


async def handle_inference_request(node, inf_handler, aggregator, env):
    req = InferenceRequest.from_dict(env.payload)
    req_id = req.request_id or str(uuid.uuid4())
    req.request_id = req_id
    if req_id in node.seen_hashes:
        return
    node.seen_hashes.add(req_id)
    result = inf_handler.compute(req.input, node.node_id)
    result.request_id = req_id
    # Feed own result to aggregator
    commit = aggregator.add_result(result)
    if commit is not None:
        logger.info(f"Inference committed for {commit.request_id}")
        await node.broadcast(node.make_env(MessageType.INFERENCE_COMMIT, commit.serialize()))
    # Send result back to originator
    resp = node.make_env(MessageType.INFERENCE_RESULT, result.serialize())
    addr = tuple(env.sender_addr)
    await node.send_msg(resp, addr)
    # Broadcast request to peers so they compute too
    await node.broadcast(node.make_env(MessageType.INFERENCE_REQUEST, req.serialize()))


async def handle_inference_commit(node, env):
    payload = env.payload
    if not isinstance(payload, dict):
        return
    request_id = payload.get("request_id")
    vector = payload.get("consensus_vector")
    block_hash = payload.get("block_hash", "")
    if request_id and vector:
        node.commit_cache[request_id] = (vector, block_hash, time.time())


async def handle_relay_heartbeat(node, state, env):
    if env.payload:
        state.relay_last_seen[env.sender_id] = env.payload.get("timestamp", time.time())
    node._touch_peer(env.sender_id)


async def handle_inference_result(node, aggregator, engine, firewall_threshold, env):
    result = InferenceResult.from_dict(env.payload)
    commit = aggregator.add_result(result)
    if commit is not None:
        logger.info(f"Inference committed for {commit.request_id}")
        await node.broadcast(node.make_env(MessageType.INFERENCE_COMMIT, commit.serialize()))

    # Accusation trigger: if this received result is a statistical outlier
    # by our local PCA measure, broadcast a FRAUD_PROOF.
    residual = await engine.calculate_novelty(result.output)
    if residual > firewall_threshold:
        logger.warning(
            f"Accusing node {result.node_id} for request {result.request_id} "
            f"(residual {residual:.4f} > threshold)"
        )
        fraud_payload = {
            "request_id": result.request_id,
            "input": result.input_hash,
            "accused_output": result.output,
            "accused_rho": result.rho,
            "accused_node_id": result.node_id,
            "accused_envelope": env.encode().decode(),
            "accuser_residual": residual,
            "firewall_threshold": firewall_threshold,
        }
        await node.broadcast(node.make_env(MessageType.FRAUD_PROOF, fraud_payload))


async def inference_loop(node, aggregator, chain, embedder):
    while True:
        await asyncio.sleep(INFERENCE_LOOP_INTERVAL)
        stale = [req_id for req_id in aggregator._pending if len(aggregator._pending[req_id]) > 0]
        for req_id in stale:
            if time.time() - hash(req_id) % 1000 > INFERENCE_STALE_SECONDS:
                del aggregator._pending[req_id]


async def mining_loop(node, chain, miner, pipeline, embedder, state, mempool):
    while True:
        await asyncio.sleep(MINING_LOOP_INTERVAL)
        # Select pending TXs, sort by fee descending, validate+apply via staging
        all_txs = mempool.all()
        all_txs.sort(key=lambda d: Transaction.from_dict(d).fee, reverse=True)
        block_txs = []
        if all_txs:
            staged = StagingState(state)
            for tx_data in all_txs:
                tx = Transaction.from_dict(tx_data)
                th = _tx_hash(tx)
                valid, reason = validate_tx(tx, staged)
                if valid:
                    apply_tx(tx, staged)
                    block_txs.append(tx_data)
                else:
                    logger.warning(f"TX in mempool invalid: {reason}")
                    mempool.remove(th)
            if block_txs:
                staged.commit()
                logger.info(f"Applied {len(block_txs)}/{len(all_txs)} TXs to state")

        # Cap block TX count
        if block_txs:
            block_txs = block_txs[:MAX_BLOCK_TXS]

        content = f"block_{chain.height + 1}_{int(time.time())}"
        block = miner.mine_block(chain.tip, content, node.node_id, node.key)
        if block is None:
            continue
        block.tx_data = block_txs
        block.finalize(node.key)
        vector = embedder.embed(block.content)
        packet = UnifiedPacket(raw_content=block.content, vector=vector)
        await pipeline.run(packet)
        if not packet.is_valid:
            continue
        if chain.add_block(block, state, replay_txs=False, mempool=mempool):
            for tx_data in block_txs:
                th = _tx_hash(Transaction.from_dict(tx_data))
                mempool.remove(th)
            chain.save(CHAIN_FILE)
            state.checkpoint()
            node.height = chain.height
            await node.broadcast(node.make_env(MessageType.BLOCK, block.serialize()))


async def client_mode(host, port, input_str):
    from p2p.crypto import NodeKey, create_tls_context
    temp_key = NodeKey.generate()
    client_tls = create_tls_context(server_side=False)
    result_future = asyncio.get_running_loop().create_future()

    async def _listen(reader, writer):
        data = await asyncio.wait_for(reader.readline(), timeout=CLIENT_READ_TIMEOUT)
        writer.close()
        await writer.wait_closed()
        try:
            resp_env = MessageEnvelope.decode(data)
            if resp_env.type == MessageType.INFERENCE_RESULT:
                result = InferenceResult.from_dict(resp_env.payload)
                result_future.set_result(result)
            else:
                result_future.set_exception(
                    Exception(f"Unexpected response type: {resp_env.type}")
                )
        except Exception as e:
            if not result_future.done():
                result_future.set_exception(e)

    server_tls = create_tls_context(server_side=True, common_name=f"client_{temp_key.node_id}")
    srv = await asyncio.start_server(_listen, "127.0.0.1", 0, ssl=server_tls)
    listen_port = srv.sockets[0].getsockname()[1]

    req = InferenceRequest(request_id=str(uuid.uuid4()), input=input_str)
    env = MessageEnvelope(
        type=MessageType.INFERENCE_REQUEST,
        sender_id=temp_key.node_id,
        sender_addr=["127.0.0.1", listen_port],
        payload=req.serialize(),
    )
    env.seal(temp_key)

    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port, ssl=client_tls), timeout=CLIENT_CONNECT_TIMEOUT
        )
        writer.write(env.encode())
        await asyncio.wait_for(writer.drain(), timeout=CLIENT_DRAIN_TIMEOUT)
        writer.close()
        await writer.wait_closed()
    except Exception as e:
        srv.close()
        await srv.wait_closed()
        print(f"Connection failed: {e}")
        return

    try:
        result = await asyncio.wait_for(result_future, timeout=CLIENT_RESULT_WAIT_TIMEOUT)
        print(f"request_id: {result.request_id}")
        print(f"rho: {result.rho:.4f}")
        print(f"output (first 8): {result.output[:8]}...")
        print(f"output dim: {len(result.output)}")
    except asyncio.TimeoutError:
        print("Timed out waiting for inference result")
    finally:
        srv.close()
        await srv.wait_closed()


async def status_mode(host: str, port: int):
    from p2p.protocol import MessageType, MessageEnvelope
    from p2p.crypto import NodeKey, create_tls_context
    temp_key = NodeKey.generate()
    client_tls = create_tls_context(server_side=False)
    resp_future = asyncio.get_running_loop().create_future()

    async def _listen(reader, writer):
        data = await asyncio.wait_for(reader.readline(), timeout=STATUS_READ_TIMEOUT)
        writer.close()
        await writer.wait_closed()
        try:
            resp_future.set_result(MessageEnvelope.decode(data))
        except Exception as e:
            if not resp_future.done():
                resp_future.set_exception(e)

    server_tls = create_tls_context(server_side=True, common_name=f"client_{temp_key.node_id}")
    srv = await asyncio.start_server(_listen, "127.0.0.1", 0, ssl=server_tls)
    listen_port = srv.sockets[0].getsockname()[1]

    ping = MessageEnvelope(
        type=MessageType.HANDSHAKE,
        sender_id=temp_key.node_id,
        sender_addr=["127.0.0.1", listen_port],
        payload={"ping": True, "height": 0, "peers": []},
        seq=1,
    )
    ping.seal(temp_key)

    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port, ssl=client_tls), timeout=STATUS_CONNECT_TIMEOUT
        )
        writer.write(ping.encode())
        await asyncio.wait_for(writer.drain(), timeout=STATUS_DRAIN_TIMEOUT)
        writer.close()
        await writer.wait_closed()
    except Exception as e:
        srv.close()
        await srv.wait_closed()
        print(f"Connection failed: {e}")
        return

    try:
        resp = await asyncio.wait_for(resp_future, timeout=STATUS_RESPONSE_WAIT_TIMEOUT)
        if resp.type == MessageType.HANDSHAKE and resp.payload.get("pong"):
            p = resp.payload
            print(f"Node ID:       {resp.sender_id}")
            print(f"Height:        {p.get('height', '?')}")
            print(f"Peers known:   {len(p.get('peers', []))}")
            if p.get("peers"):
                for pid, addr in p["peers"]:
                    print(f"  Peer {pid} @ {addr}")
        else:
            print(f"Unexpected response type: {resp.type}")
    except asyncio.TimeoutError:
        print("Status check timed out")
    finally:
        srv.close()
        await srv.wait_closed()


async def stdin_publish(node, pipeline, embedder):
    loop = asyncio.get_running_loop()
    while True:
        line = await loop.run_in_executor(None, sys.stdin.readline)
        if line and line.strip():
            content = line.strip()
            packet = UnifiedPacket(raw_content=content)
            await pipeline.run(packet)
            if packet.is_valid:
                await node.broadcast(node.make_env(MessageType.GOSSIP, {"raw_content": content}))
            else:
                logger.warning(f"Publish blocked: {packet.reason}")


async def main(args):
    cfg = ConfigManager("config.json")
    host = cfg.get("network", {}).get("host", "127.0.0.1")

    if EMBEDDING_MODE == "semantic":
        try:
            embedder = SemanticEmbedder(model_name=EMBEDDING_MODEL_NAME)
            logger.info(f"Using SemanticEmbedder mode={EMBEDDING_MODE} model={EMBEDDING_MODEL_NAME}")
        except Exception as e:
            logger.warning(f"Failed to init SemanticEmbedder: {e}, falling back to CreaseEmbed")
            embedder = CreaseEmbed()
    else:
        embedder = CreaseEmbed()
    firewall_threshold = FIREWALL_THRESHOLD

    engine = HyperbolicEngine()
    pipeline = IngressPipeline()
    pipeline.add_handler(IngressHandler())
    pipeline.add_handler(SemanticHandler(engine, firewall_threshold))

    chain = Chain(embedder)
    if os.path.exists(CHAIN_FILE):
        chain.load(CHAIN_FILE)

    # ── Ledger state ──
    state = State()
    state.restore()
    # Genesis supply on first boot (node_id will be set after node creation)
    if chain.height == 0 and len(state.accounts) == 0:
        state.apply_delta(0, liquid_delta=GENESIS_SUPPLY)  # mint account
        state.checkpoint()
        logger.info(f"Minted GENESIS_SUPPLY={GENESIS_SUPPLY} to address 0")

    mempool = Mempool()

    miner = CreaseMiner(embedder, target_rho=TARGET_RHO)
    inf_handler = InferenceHandler(embedder)
    aggregator = InferenceAggregator(quorum=QUORUM)

    node = P2PNode(host, args.port)
    node.load_routing()
    # Ensure node has an account in state
    state.get_or_create(node.node_id)
    state.checkpoint()

    if args.peer_id is None:
        args.peer_id = 0  # unknown — handshake will discover
    print(f"--- NODE ID: {node.node_id} ---", flush=True)
    print(f"--- BALANCE: {state.get_or_create(node.node_id).total} ---", flush=True)

    if args.peer_id is not None and args.peer_port is not None:
        node.seed_peer(args.peer_id, (args.peer_host, args.peer_port))
        rid = await node.ping_peer((args.peer_host, args.peer_port), args.peer_id)
        if rid is not None:
            logger.info(f"Boot handshake with peer {rid} succeeded")

    server = await asyncio.start_server(node.stream_handler, host, node.port, ssl=node.server_tls_ctx)
    logger.info(f"Listening on {host}:{node.port}")

    node.register_handler(MessageType.GOSSIP, lambda env: handle_gossip(node, pipeline, embedder, env))
    node.register_handler(MessageType.BLOCK, lambda env: handle_block(node, chain, embedder, env, state, mempool))
    node.register_handler(MessageType.SYNC_REQUEST, lambda env: handle_sync_request(node, chain, env))
    node.register_handler(MessageType.SYNC_RESPONSE, lambda env: handle_sync_response(node, chain, embedder, env, state, mempool))
    node.register_handler(MessageType.HANDSHAKE, lambda env: handle_handshake(node, env))
    node.height = chain.height
    node.register_handler(MessageType.INFERENCE_REQUEST, lambda env: handle_inference_request(node, inf_handler, aggregator, env))
    node.register_handler(MessageType.INFERENCE_RESULT, lambda env: handle_inference_result(node, aggregator, engine, firewall_threshold, env))
    node.register_handler(MessageType.INFERENCE_COMMIT, lambda env: handle_inference_commit(node, env))
    node.register_handler(MessageType.FRAUD_PROOF, lambda env: handle_fraud_proof(node, engine, env, state))
    node.register_handler(MessageType.TX_TRANSFER, lambda env: handle_tx(node, state, mempool, env))
    node.register_handler(MessageType.TX_STAKE, lambda env: handle_tx(node, state, mempool, env))
    node.register_handler(MessageType.TX_UNSTAKE, lambda env: handle_tx(node, state, mempool, env))
    node.register_handler(MessageType.TX_SLASH, lambda env: handle_tx(node, state, mempool, env))
    node.register_handler(MessageType.RELAY_HEARTBEAT, lambda env: handle_relay_heartbeat(node, state, env))

    async with server:
        shutdown_event = asyncio.Event()

        def _signal_handler():
            logger.info("Shutdown signal received — saving state...")
            chain.save(CHAIN_FILE)
            state.checkpoint()
            shutdown_event.set()

        loop = asyncio.get_running_loop()
        for sig in ("SIGINT", "SIGTERM"):
            try:
                loop.add_signal_handler(getattr(signal, sig), _signal_handler)
            except (AttributeError, NotImplementedError):
                pass  # signal not available on this platform

        asyncio.create_task(server.serve_forever())
        asyncio.create_task(stdin_publish(node, pipeline, embedder))
        asyncio.create_task(mining_loop(node, chain, miner, pipeline, embedder, state, mempool))
        asyncio.create_task(inference_loop(node, aggregator, chain, embedder))
        asyncio.create_task(node.refresh_loop())
        logger.info(f"Node ready. Mining every {MINING_LOOP_INTERVAL}s, inference quorum={QUORUM}")

        await shutdown_event.wait()
        logger.info("Node shut down cleanly")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=6001)
    parser.add_argument("--peer-id", type=int, default=None)
    parser.add_argument("--peer-port", type=int, default=None)
    parser.add_argument("--peer-host", type=str, default="127.0.0.1")
    parser.add_argument("--calibration", type=str, default="calibration.npz")
    parser.add_argument("--client", type=str, default=None, nargs="?",
                        help="Client mode: submit inference input and print result")
    parser.add_argument("--connect", type=str, default=None,
                        help="Target host:port (for --client or --status)")
    parser.add_argument("--status", action="store_true",
                        help="Connect to a node and print diagnostics")
    _args = parser.parse_args()

    if _args.client is not None:
        _input = _args.client if _args.client else "default inference input"
        _connect = _args.connect or "127.0.0.1:6001"
        _host, _port = _connect.split(":")
        asyncio.run(client_mode(_host, int(_port), _input))
    elif _args.status:
        _connect = _args.connect or "127.0.0.1:6001"
        _host, _port = _connect.split(":")
        asyncio.run(status_mode(_host, int(_port)))
    else:
        asyncio.run(main(_args))
