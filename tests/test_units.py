"""
Unit tests for p2p/protocol, p2p/routing, core/engine, core/crease_embed,
inference/aggregator, and inference/handler.
"""

import hashlib
import sys
import os
import json
import asyncio

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from p2p.protocol import MessageEnvelope, MessageType, PROTOCOL_VERSION, MAX_ENVELOPE_BYTES
from p2p.crypto import NodeKey
from p2p.routing import GeodesicTable
from core.engine import HyperbolicEngine
from core.crease_embed import CreaseEmbed
from inference.aggregator import InferenceAggregator
from inference.handler import InferenceHandler
from inference.protocol import InferenceRequest, InferenceResult, InferenceCommit

import numpy as np


# ── Protocol Tests ──

def test_envelope_seal_verify():
    key = NodeKey.generate()
    env = MessageEnvelope(type=MessageType.GOSSIP, sender_id=key.node_id,
                          sender_addr=["127.0.0.1", 9999], payload={"hello": "world"}, seq=1)
    env.seal(key)
    assert env.version == PROTOCOL_VERSION
    assert env.pubkey == key.public_key_bytes.hex()
    assert env.signature
    assert env.verify() is True
    print("  [OK] Envelope seal and verify")


def test_envelope_tamper():
    key = NodeKey.generate()
    env = MessageEnvelope(type=MessageType.GOSSIP, sender_id=key.node_id,
                          sender_addr=["127.0.0.1", 9999], payload={"msg": "test"}, seq=1)
    env.seal(key)
    env.payload = {"msg": "tampered"}
    assert env.verify() is False
    print("  [OK] Tampered envelope rejected")


def test_envelope_encode_decode():
    key = NodeKey.generate()
    env = MessageEnvelope(type=MessageType.BLOCK, sender_id=key.node_id,
                          sender_addr=["127.0.0.1", 8888], payload={"index": 5}, seq=2)
    env.seal(key)
    data = env.encode()
    decoded = MessageEnvelope.decode(data)
    assert decoded.type == env.type
    assert decoded.sender_id == env.sender_id
    assert decoded.payload == env.payload
    assert decoded.verify() is True
    print("  [OK] Envelope encode/decode round-trip")


def test_decode_invalid_inputs():
    # Non-dict
    try:
        MessageEnvelope.decode(b'"string_root"')
        assert False, "Should have raised"
    except ValueError:
        pass
    # Missing fields
    try:
        MessageEnvelope.decode(b'{}')
        assert False, "Should have raised"
    except ValueError:
        pass
    # Wrong types
    try:
        MessageEnvelope.decode(b'{"version": "bad", "type": 1, "sender_id": 0, "sender_addr": [], "seq": 0}')
        assert False, "Should have raised"
    except ValueError:
        pass
    # Oversized
    try:
        MessageEnvelope.decode(b"x" * (MAX_ENVELOPE_BYTES + 1))
        assert False, "Should have raised"
    except ValueError:
        pass
    print("  [OK] Invalid decode inputs rejected")


# ── Routing Tests ──

def test_geodesic_table_basic():
    lm = [0.1] * 48
    gt = GeodesicTable(node_id=1, landmark=lm, max_peers=4)
    assert gt.add_peer(10, ("10.0.0.1", 9000))
    assert gt.add_peer(20, ("20.0.0.2", 9000))
    assert gt.add_peer(30, ("30.0.0.3", 9000))
    assert gt.add_peer(40, ("40.0.0.4", 9000))
    assert not gt.add_peer(50, ("50.0.0.5", 9000))  # full
    assert gt.has_peer(10)
    assert not gt.has_peer(50)
    all_p = gt.all_peers()
    assert len(all_p) == 4
    assert len(all_p[0]) == 3  # (pid, addr, landmark)
    gt.evict(10)
    assert not gt.has_peer(10)
    assert len(gt.all_peers()) == 3
    print("  [OK] GeodesicTable add/evict/all_peers")


def test_geodesic_table_nearest():
    lm = [0.1] * 48
    gt = GeodesicTable(node_id=1, landmark=lm, max_peers=10)
    gt.add_peer(10, ("10.0.0.1", 9000), landmark=[0.01] * 48)
    gt.add_peer(20, ("20.0.0.2", 9000), landmark=[0.9] * 48)
    gt.add_peer(30, ("30.0.0.3", 9000), landmark=[0.05] * 48)
    near = gt.nearest([0.01] * 48, k=2)
    assert len(near) == 2
    assert near[0][0] == 10  # closest to [0.01]
    print("  [OK] GeodesicTable nearest")


def test_geodesic_table_add_existing():
    gt = GeodesicTable(node_id=1, landmark=[0.1] * 48, max_peers=10)
    assert gt.add_peer(10, ("10.0.0.1", 9000), landmark=[0.2] * 48)
    assert gt.add_peer(10, ("10.0.0.1", 9000))  # no-op, already exists
    assert len(gt.all_peers()) == 1
    print("  [OK] GeodesicTable add existing peer")


def test_geodesic_table_serialize():
    gt = GeodesicTable(node_id=1, landmark=[0.1] * 48, max_peers=10)
    gt.add_peer(10, ("10.0.0.1", 9000), landmark=[0.2] * 48)
    gt.add_peer(20, ("20.0.0.2", 9000), landmark=[0.3] * 48)
    data = gt.serialize()
    assert len(data) == 2
    assert len(data[0]) == 3
    gt2 = GeodesicTable(node_id=2, landmark=[0.0] * 48, max_peers=10)
    gt2.deserialize(data)
    assert len(gt2.all_peers()) == 2
    assert gt2.has_peer(10)
    assert gt2.has_peer(20)
    print("  [OK] GeodesicTable serialize/deserialize")


def test_geodesic_table_backward_compat():
    gt = GeodesicTable(node_id=1, landmark=[0.1] * 48, max_peers=10)
    gt.deserialize([(10, ["10.0.0.1", 9000])])  # old 2-tuple format
    assert gt.has_peer(10)
    print("  [OK] GeodesicTable backward compat deserialize")


# ── Hyperbolic Engine Tests ──

def test_hyperbolic_engine():
    from core.hyperbolic import exp_map_zero
    engine = HyperbolicEngine()

    async def run():
        origin = np.zeros(48, dtype=np.float32)
        r_origin = await engine.calculate_novelty(origin)
        assert r_origin < 1e-4, f"Expected novelty ~0 at origin, got {r_origin:.6f}"

        far_point = exp_map_zero(np.ones(48, dtype=np.float32) * 0.9)
        r_far = await engine.calculate_novelty(far_point)
        assert r_far > 0.5, f"Expected higher novelty far from origin, got {r_far:.4f}"
        assert r_far > r_origin, "Far point should have higher novelty than origin"
        print("  [OK] HyperbolicEngine novelty calculation")
    asyncio.run(run())


# ── CreaseEmbed Tests ──

def test_embed_deterministic():
    e = CreaseEmbed()
    v1 = e.embed("hello world")
    v2 = e.embed("hello world")
    assert v1 == v2, "Same content should produce same embedding"
    print("  [OK] CreaseEmbed deterministic")


def test_embed_different():
    e = CreaseEmbed()
    v1 = e.embed("hello")
    v2 = e.embed("world")
    assert v1 != v2, "Different content should produce different embeddings"
    print("  [OK] CreaseEmbed different content -> different embedding")


def test_rho_range():
    e = CreaseEmbed()
    r = e.rho("test content")
    assert 0.0 <= r <= 1.0, f"rho should be in [0,1], got {r}"
    print("  [OK] CreaseEmbed rho in valid range")


# ── InferenceAggregator Tests ──

def _make_point(base, noise_std=0.01):
    from core.hyperbolic import exp_map_zero
    import numpy as np
    rng = np.random.RandomState(42)
    base_v = rng.randn(48).astype(np.float32) * 0.1
    base_pt = exp_map_zero(base_v)
    noise = rng.randn(48).astype(np.float32) * noise_std
    return exp_map_zero(base_v + noise).tolist()


def test_aggregator_quorum_not_reached():
    agg = InferenceAggregator(quorum=3)
    out = _make_point(None, 0.01)
    r1 = InferenceResult(request_id="test-1", input_hash="abc", output=out, rho=0.5, node_id=100)
    result = agg.add_result(r1)
    assert result is None, "Should not commit before quorum"
    print("  [OK] Aggregator no commit before quorum")


def test_aggregator_quorum_reached():
    agg = InferenceAggregator(quorum=2, similarity_threshold=0.5)
    base = _make_point(None, 0.01)
    nearby = _make_point(None, 0.001)
    r1 = InferenceResult(request_id="test-2", input_hash="abc", output=base, rho=0.5, node_id=100)
    r2 = InferenceResult(request_id="test-2", input_hash="abc", output=nearby, rho=0.5, node_id=101)
    agg.add_result(r1)
    commit = agg.add_result(r2)
    assert commit is not None, "Should commit at quorum"
    assert commit.request_id == "test-2"
    assert len(commit.consensus_vector) == 48
    print("  [OK] Aggregator commits at quorum")


def test_aggregator_divergent_dropped():
    agg = InferenceAggregator(quorum=2, similarity_threshold=0.3)
    from core.hyperbolic import exp_map_zero
    import numpy as np
    rng = np.random.RandomState(1)
    v1 = rng.randn(48).astype(np.float32) * 0.1
    v2 = rng.randn(48).astype(np.float32) * 0.1 + 1.0  # different direction
    p1 = exp_map_zero(v1).tolist()
    p2 = exp_map_zero(v2).tolist()
    r1 = InferenceResult(request_id="test-3", input_hash="abc", output=p1, rho=0.5, node_id=100)
    r2 = InferenceResult(request_id="test-3", input_hash="abc", output=p2, rho=0.5, node_id=101)
    agg.add_result(r1)
    commit = agg.add_result(r2)
    assert commit is None, "Divergent results should not commit"
    print("  [OK] Aggregator drops divergent results")


# ── InferenceHandler Tests ──

def test_inference_handler():
    embedder = CreaseEmbed()
    handler = InferenceHandler(embedder)
    result = handler.compute("unit test input", node_id=42)
    assert isinstance(result, InferenceResult)
    assert result.input_hash == hashlib.sha256("unit test input".encode()).hexdigest()
    assert len(result.output) > 0
    assert result.rho > 0.0
    print("  [OK] InferenceHandler compute")


# ── Runner ──

if __name__ == "__main__":
    print("=== Unit Tests ===\n")

    test_envelope_seal_verify()
    test_envelope_tamper()
    test_envelope_encode_decode()
    test_decode_invalid_inputs()
    test_geodesic_table_basic()
    test_geodesic_table_nearest()
    test_geodesic_table_add_existing()
    test_geodesic_table_serialize()
    test_geodesic_table_backward_compat()
    test_hyperbolic_engine()
    test_embed_deterministic()
    test_embed_different()
    test_rho_range()
    test_aggregator_quorum_not_reached()
    test_aggregator_quorum_reached()
    test_aggregator_divergent_dropped()
    test_inference_handler()

    print("\n=== ALL UNIT CHECKS PASSED ===")
