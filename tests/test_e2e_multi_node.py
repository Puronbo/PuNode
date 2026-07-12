"""Multi-node end-to-end test — local cluster, discovery, mining, TX relay, inference.

Spins 3 plain-text P2P nodes, connects them into a mesh, mines blocks,
submits transactions, runs inference, and verifies state propagation.
"""

import sys, os, asyncio, tempfile, json, hashlib
import pytest
sys.path.insert(0, os.getcwd())

from p2p.crypto import NodeKey
from p2p.p2p_node import P2PNode
from p2p.protocol import MessageType, MessageEnvelope
from inference.protocol import InferenceResult
from core.crease_embed import CreaseEmbed
from consensus.chain import Chain
from consensus.miner import CreaseMiner
from inference.handler import InferenceHandler
from ledger.state import State
from ledger.tx import Transaction
from ledger.mempool import Mempool
from config import GENESIS_SUPPLY, TARGET_RHO

embedder = CreaseEmbed()


async def _noop_handler(env): pass


async def _handle_block(node, chain, env):
    from consensus.block import Block
    block = Block.from_dict(env.payload)
    if not chain.has_block(block.block_hash):
        chain.add_block(block, node._fake_state, replay_txs=False)
        node.height = chain.height


async def _handle_tx(node, state, mempool, env):
    tx = Transaction.from_dict(env.payload)
    if not tx.verify_signature(env.pubkey):
        return
    from p2p.crypto import make_node_id
    if make_node_id(bytes.fromhex(env.pubkey)) != tx.sender:
        return
    th = hashlib.sha256(tx.signable()).hexdigest()
    if mempool.has(th):
        return
    mempool.push(th, tx.serialize())


async def _handle_block_record(env, dest):
    dest.append(env.payload)


async def _start_node(port: int, chain: Chain, state: State,
                       mempool: Mempool) -> P2PNode:
    node = P2PNode("127.0.0.1", port, key=NodeKey.generate(),
                   server_tls_ctx=None, client_tls_ctx=None)
    state.get_or_create(node.node_id)
    node.height = chain.height

    srv = await asyncio.start_server(node.stream_handler, node.host, node.port)
    async def _serve():
        async with srv:
            await asyncio.sleep(999)
    asyncio.ensure_future(_serve())
    await asyncio.sleep(0.1)

    async def _block_cb(env): await _handle_block(node, chain, env)
    async def _tx_cb(env): await _handle_tx(node, state, mempool, env)
    node.register_handler(MessageType.BLOCK, _block_cb)
    node.register_handler(MessageType.TX_TRANSFER, _tx_cb)
    node.register_handler(MessageType.TX_STAKE, _tx_cb)
    node.register_handler(MessageType.TX_UNSTAKE, _tx_cb)
    node.register_handler(MessageType.HANDSHAKE, _noop_handler)
    return node


async def _mesh(nodes: list[P2PNode]):
    for i, a in enumerate(nodes):
        for b in nodes[i+1:]:
            a.seed_peer(b.node_id, (b.host, b.port))
            rid = await a.ping_peer((b.host, b.port), b.node_id)
            assert rid == b.node_id, f"Mesh link {a.port}->{b.port} failed: {rid}"


# ────────────────────────────────────────────────────────────
# Tests
# ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_discovery():
    """Two nodes handshake and appear in each other's routing tables."""
    n1 = P2PNode("127.0.0.1", 19101, key=NodeKey.generate(),
                  server_tls_ctx=None, client_tls_ctx=None)
    n2 = P2PNode("127.0.0.1", 19102, key=NodeKey.generate(),
                  server_tls_ctx=None, client_tls_ctx=None)
    n1.register_handler(MessageType.HANDSHAKE, _noop_handler)
    n2.register_handler(MessageType.HANDSHAKE, _noop_handler)
    s1 = await asyncio.start_server(n1.stream_handler, n1.host, n1.port)
    s2 = await asyncio.start_server(n2.stream_handler, n2.host, n2.port)
    async def _s():
        async with s1, s2:
            await asyncio.sleep(999)
    asyncio.ensure_future(_s())
    await asyncio.sleep(0.2)

    n1.seed_peer(n2.node_id, (n2.host, n2.port))
    rid = await n1.ping_peer((n2.host, n2.port), n2.node_id)
    assert rid == n2.node_id
    peers_n1 = set(p[0] for p in n1.routing_table.all_peers())
    peers_n2 = set(p[0] for p in n2.routing_table.all_peers())
    assert n2.node_id in peers_n1, f"n1 missing n2: {peers_n1}"
    assert n1.node_id in peers_n2, f"n2 missing n1: {peers_n2}"
    s1.close()
    s2.close()
    await s1.wait_closed()
    await s2.wait_closed()
    print("  [OK] test_discovery — bidirectional routing")


@pytest.mark.asyncio
async def test_block_propagation():
    """Mine a block on node A, node B receives it via broadcast."""
    state_a, state_b = State(), State()
    state_a.restore = lambda: None
    state_b.restore = lambda: None
    if not state_a.accounts:
        state_a.apply_delta(0, liquid_delta=GENESIS_SUPPLY)
        state_b.apply_delta(0, liquid_delta=GENESIS_SUPPLY)

    chain_a = Chain(embedder)
    chain_b = Chain(embedder)
    miner = CreaseMiner(embedder, target_rho=TARGET_RHO)

    n1 = P2PNode("127.0.0.1", 19103, key=NodeKey.generate(),
                  server_tls_ctx=None, client_tls_ctx=None)
    n2 = P2PNode("127.0.0.1", 19104, key=NodeKey.generate(),
                  server_tls_ctx=None, client_tls_ctx=None)
    state_a.get_or_create(n1.node_id)
    state_b.get_or_create(n2.node_id)

    n1._fake_state = state_a
    n2._fake_state = state_b
    n1.register_handler(MessageType.HANDSHAKE, _noop_handler)
    n2.register_handler(MessageType.HANDSHAKE, _noop_handler)

    s1 = await asyncio.start_server(n1.stream_handler, n1.host, n1.port)
    s2 = await asyncio.start_server(n2.stream_handler, n2.host, n2.port)
    async def _s():
        async with s1, s2:
            await asyncio.sleep(999)
    asyncio.ensure_future(_s())
    await asyncio.sleep(0.2)

    registered_blocks_b = []
    async def _block_cb(env): await _handle_block_record(env, registered_blocks_b)
    n2.register_handler(MessageType.BLOCK, _block_cb)

    await _mesh([n1, n2])

    content = f"block_1_{asyncio.get_running_loop().time()}"
    block = miner.mine_block(chain_a.tip, content, n1.node_id, n1.key)
    assert block is not None, "Failed to mine block"
    block.tx_data = []
    block.finalize(n1.key)
    chain_a.add_block(block, state_a, replay_txs=False, mempool=Mempool())
    n1.height = chain_a.height

    await n1.broadcast(n1.make_env(MessageType.BLOCK, block.serialize()))
    await asyncio.sleep(0.5)

    assert len(registered_blocks_b) >= 1, "n2 did not receive block"
    print(f"  [OK] test_block_propagation — mined block #{block.index} rho={block.rho:.4f} propagated to n2")
    s1.close()
    s2.close()
    await s1.wait_closed()
    await s2.wait_closed()


@pytest.mark.asyncio
async def test_tx_relay():
    """Submit a TX on node A, node B receives it via gossip."""
    state_a, state_b = State(), State()
    state_a.restore = lambda: None
    state_b.restore = lambda: None
    if not state_a.accounts:
        state_a.apply_delta(0, liquid_delta=GENESIS_SUPPLY)
        state_b.apply_delta(0, liquid_delta=GENESIS_SUPPLY)

    n1 = P2PNode("127.0.0.1", 19105, key=NodeKey.generate(),
                  server_tls_ctx=None, client_tls_ctx=None)
    n2 = P2PNode("127.0.0.1", 19106, key=NodeKey.generate(),
                  server_tls_ctx=None, client_tls_ctx=None)
    state_a.get_or_create(n1.node_id)
    state_b.get_or_create(n2.node_id)

    mempool_b = Mempool()
    n1.register_handler(MessageType.HANDSHAKE, _noop_handler)
    async def _tx_n2_cb(env): await _handle_tx(n2, state_b, mempool_b, env)
    n2.register_handler(MessageType.HANDSHAKE, _noop_handler)
    n2.register_handler(MessageType.TX_TRANSFER, _tx_n2_cb)
    n2.register_handler(MessageType.TX_STAKE, _tx_n2_cb)
    n2.register_handler(MessageType.TX_UNSTAKE, _tx_n2_cb)

    s1 = await asyncio.start_server(n1.stream_handler, n1.host, n1.port)
    s2 = await asyncio.start_server(n2.stream_handler, n2.host, n2.port)
    async def _s():
        async with s1, s2:
            await asyncio.sleep(999)
    asyncio.ensure_future(_s())
    await asyncio.sleep(0.2)
    await _mesh([n1, n2])

    tx = Transaction(type=MessageType.TX_TRANSFER, sender=n1.node_id,
                     recipient=0, amount=10, fee=0.01, nonce=1)
    tx.seal(n1.key)
    env = n1.make_env(MessageType.TX_TRANSFER, tx.serialize())
    await n1.broadcast(env)
    await asyncio.sleep(0.3)

    assert mempool_b.count() >= 1, "n2 did not receive TX"
    print(f"  [OK] test_tx_relay — TX from n1 reached n2 mempool ({mempool_b.count()} tx(s))")
    s1.close()
    s2.close()
    await s1.wait_closed()
    await s2.wait_closed()


@pytest.mark.asyncio
async def test_inference():
    """Client sends INFERENCE_REQUEST to a node and receives INFERENCE_RESULT."""
    n1 = P2PNode("127.0.0.1", 19107, key=NodeKey.generate(),
                  server_tls_ctx=None, client_tls_ctx=None)
    inf_handler = InferenceHandler(embedder)
    n1.register_handler(MessageType.HANDSHAKE, _noop_handler)

    s1 = await asyncio.start_server(n1.stream_handler, n1.host, n1.port)
    async def _s():
        async with s1:
            await asyncio.sleep(999)
    asyncio.ensure_future(_s())
    await asyncio.sleep(0.2)

    async def _inf_cb(env): await _handle_inference(n1, inf_handler, env)
    n1.register_handler(MessageType.INFERENCE_REQUEST, _inf_cb)

    # Client: create a temp key and a listener for the response
    temp_key = NodeKey.generate()
    result_future = asyncio.get_running_loop().create_future()

    async def _client_listen(reader, writer):
        data = await asyncio.wait_for(reader.readline(), timeout=5.0)
        writer.close()
        await writer.wait_closed()
        try:
            resp_env = MessageEnvelope.decode(data)
            if resp_env.type == MessageType.INFERENCE_RESULT:
                result = InferenceResult.from_dict(resp_env.payload)
                if not result_future.done():
                    result_future.set_result(result)
        except Exception as e:
            if not result_future.done():
                result_future.set_exception(e)

    client_server = await asyncio.start_server(_client_listen, "127.0.0.1", 0)
    client_port = client_server.sockets[0].getsockname()[1]

    async def _cs():
        async with client_server:
            await asyncio.sleep(999)
    asyncio.ensure_future(_cs())
    await asyncio.sleep(0.1)

    req_env = MessageEnvelope(
        type=MessageType.INFERENCE_REQUEST,
        sender_id=temp_key.node_id,
        sender_addr=["127.0.0.1", client_port],
        payload={"request_id": "e2e-test-001", "input": "hello hyperbolic world"},
    )
    req_env.seal(temp_key)

    reader, writer = await asyncio.open_connection(n1.host, n1.port)
    writer.write(req_env.encode())
    await writer.drain()
    writer.close()
    await writer.wait_closed()

    result = await asyncio.wait_for(result_future, timeout=5.0)
    assert result.request_id == "e2e-test-001"
    assert len(result.output) == 48
    assert result.rho > 0.3
    client_server.close()
    s1.close()
    await client_server.wait_closed()
    await s1.wait_closed()
    print(f"  [OK] test_inference — rho={result.rho:.4f} output_dim={len(result.output)}")


async def _handle_inference(node, handler, env):
    payload = env.payload
    result = handler.compute(payload.get("input", ""), node.node_id)
    result.request_id = payload.get("request_id", "")
    resp = node.make_env(MessageType.INFERENCE_RESULT, result.serialize())
    addr = tuple(env.sender_addr)
    await asyncio.sleep(0.05)
    await node.send_msg(resp, addr)


async def run():
    print("=== Multi-Node E2E Test ===\n")
    await test_discovery()
    await test_block_propagation()
    await test_tx_relay()
    await test_inference()
    print("\n=== ALL E2E CHECKS PASSED ===")


if __name__ == "__main__":
    asyncio.run(run())
