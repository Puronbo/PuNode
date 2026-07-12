"""P2P two-node integration test — handshake, routing, messaging."""

import sys, os, asyncio
import pytest
sys.path.insert(0, os.getcwd())

from p2p.crypto import NodeKey
from p2p.p2p_node import P2PNode
from p2p.protocol import MessageType


@pytest.mark.asyncio
async def test_handshake():
    n1 = P2PNode("127.0.0.1", 19011, key=NodeKey.generate(),
                  server_tls_ctx=None, client_tls_ctx=None)
    n2 = P2PNode("127.0.0.1", 19012, key=NodeKey.generate(),
                  server_tls_ctx=None, client_tls_ctx=None)

    srv1 = await asyncio.start_server(n1.stream_handler, n1.host, n1.port)
    srv2 = await asyncio.start_server(n2.stream_handler, n2.host, n2.port)

    async def serve():
        async with srv1, srv2:
            await asyncio.sleep(0.5)

    asyncio.ensure_future(serve())
    await asyncio.sleep(0.3)

    # 1 — Ping/pong handshake
    n1.seed_peer(n2.node_id, (n2.host, n2.port))
    rid = await n1.ping_peer((n2.host, n2.port), n2.node_id)
    assert rid == n2.node_id, f"Handshake fail: {rid} != {n2.node_id}"
    print("  [OK] Handshake ping/pong")

    # 2 — Routing table populated on both sides
    def has_peer(table, pid):
        return any(pid == p[0] for p in table.all_peers())
    assert has_peer(n1.routing_table, n2.node_id), "n1 missing n2"
    assert has_peer(n2.routing_table, n1.node_id), "n2 missing n1"
    print("  [OK] Bidirectional routing")

    # 3 — Send direct message
    env = n1.make_env(MessageType.HANDSHAKE, {"hello": "from n1"})
    assert await n1.send_msg(env, (n2.host, n2.port)), "send_msg failed"
    print("  [OK] Direct message send")

    # 4 — Broadcast (no crash)
    bc = n1.make_env(MessageType.GOSSIP, {"data": "broadcast test"})
    await n1.broadcast(bc)
    await asyncio.sleep(0.1)
    print("  [OK] Broadcast completes")

    srv1.close()
    srv2.close()
    await srv1.wait_closed()
    await srv2.wait_closed()

    print("\n=== P2P INTEGRATION ALL CHECKS PASSED ===")


if __name__ == "__main__":
    asyncio.run(test_handshake())
