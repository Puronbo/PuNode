"""
End-to-end fraud proof loop.

Simulates three parties:
  - Accused: an honest node that produces a valid INFERENCE_RESULT
  - Fraudster: a malicious node that produces an output far outside
    the normal distribution
  - Verifier: a watching node that receives a FRAUD_PROOF, independently
    recomputes the residual, and blacklists if it exceeds threshold

No P2P transport needed — we construct, seal, and verify signed envelopes
directly in memory.
"""

import asyncio
import hashlib
import sys
import os
import json
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from p2p.crypto import NodeKey, make_node_id
from p2p.protocol import MessageEnvelope, MessageType
from core.engine import HyperbolicEngine
from core.crease_embed import CreaseEmbed
from handlers.fraud import handle_fraud_proof, SLASH_PERCENT
from p2p.p2p_node import BLACKLIST_TTL_BLOCKS, SLASH_CORROBORATION_K
from ledger.state import State

# Reuse calibration if available, otherwise synthetic.
CAL_PATH = os.path.join(os.path.dirname(__file__), "..", "calibration.npz")
if os.path.exists(CAL_PATH):
    cal = np.load(CAL_PATH, allow_pickle=False)
    threshold = float(cal.get("threshold", 5.6))
else:
    threshold = 5.6

embedder = CreaseEmbed()
engine = HyperbolicEngine()


def make_result(node_key: NodeKey, request_id: str, content: str) -> MessageEnvelope:
    output = embedder.embed(content)
    payload = {
        "request_id": request_id,
        "input_hash": hashlib.sha256(content.encode()).hexdigest(),
        "output": output,
        "rho": embedder.rho(content),
        "node_id": node_key.node_id,
    }
    env = MessageEnvelope(
        type=MessageType.INFERENCE_RESULT,
        sender_id=node_key.node_id,
        sender_addr=["127.0.0.1", 9999],
        payload=payload,
        seq=1,
    )
    env.seal(node_key)
    return env


async def run():
    print("=== Phase 2 Fraud Proof — End-to-End Test ===\n")

    # ── Generate identities ──
    honest_key = NodeKey.generate()
    fraud_key = NodeKey.generate()
    verifier_key = NodeKey.generate()

    request_id = "test-fraud-001"

    # ── Honest result: use a message that looks like calibration corpus ──
    # These are the templates from fit_pca.py; they produce low residuals.
    honest_content = "Transaction 123456 confirmed at 789012"
    honest_env = make_result(honest_key, request_id, honest_content)
    honest_output = honest_env.payload["output"]
    honest_residual = await engine.calculate_novelty(honest_output)
    print(f"Honest output residual: {honest_residual:.4f}  (threshold={threshold:.4f})")
    assert honest_residual < threshold, f"Honest result should be below threshold, got {honest_residual:.4f}"
    print("  [OK] Honest result passes firewall")

    # ── Fraudulent result: embed(random noise) — likely outlier ──
    fraud_content = "!" * 500 + "zzz" * 200  # very unusual content
    fraud_env = make_result(fraud_key, request_id, fraud_content)
    fraud_output = fraud_env.payload["output"]
    fraud_residual = await engine.calculate_novelty(fraud_output)
    print(f"\nFraudulent output residual: {fraud_residual:.4f}  (threshold={threshold:.4f})")
    if fraud_residual <= threshold:
        # The random content might occasionally land in normal range.
        # Force it out via a large hyperbolic tangent (stays inside the ball).
        from core.hyperbolic import exp_map_zero
        import numpy as np
        far_v = np.random.randn(48).astype(np.float32) * 5.0
        far_p = exp_map_zero(far_v)  # near boundary but norm < 1
        distorted = far_p.tolist()
        fraud_output = distorted
        fraud_env.payload["output"] = distorted
        fraud_env.seal(fraud_key)  # re-seal with updated payload
        fraud_residual = await engine.calculate_novelty(fraud_output)
        print(f"  After distortion: {fraud_residual:.4f}")
    assert fraud_residual > threshold, "Fraudulent output should exceed threshold"
    print("  [OK] Fraudulent output exceeds firewall")

    # ── Verifier constructs a FRAUD_PROOF as if seen in the wild ──
    fraud_proof_payload = {
        "request_id": request_id,
        "input": honest_content,
        "accused_output": fraud_output,
        "accused_rho": fraud_env.payload["rho"],
        "accused_node_id": fraud_key.node_id,  # trust but verify — we derive from pubkey
        "accused_envelope": fraud_env.encode().decode().strip(),
        "accuser_residual": fraud_residual,
        "firewall_threshold": threshold,
    }
    proof_env = MessageEnvelope(
        type=MessageType.FRAUD_PROOF,
        sender_id=verifier_key.node_id,
        sender_addr=["127.0.0.1", 7777],
        payload=fraud_proof_payload,
        seq=1,
    )
    proof_env.seal(verifier_key)

    # ── Simulate a receiving node ──
    class FakeNode:
        def __init__(self):
            self.node_id = verifier_key.node_id
            self.blacklist: dict[int, int] = {}
            self.height = 9999
            self.commit_cache: dict[str, tuple] = {}
            self.corroborations: dict[int, dict[int, float]] = {}

        def is_blacklisted(self, node_id: int) -> bool:
            entry = self.blacklist.get(node_id)
            if entry is None:
                return False
            if self.height >= entry:
                del self.blacklist[node_id]
                return False
            return True

    receiver = FakeNode()

    # Run the fraud handler as the receiving node would
    await handle_fraud_proof(receiver, engine, proof_env)

    # ── Verify blacklist ──
    expected_id = make_node_id(bytes.fromhex(fraud_env.pubkey))
    print(f"\nExpected blacklist entry: {expected_id}")
    print(f"Actual blacklist:         {receiver.blacklist}")
    assert expected_id in receiver.blacklist, "Fraudster should be blacklisted"
    print("  [OK] Fraudster correctly blacklisted")

    # ── Honest node should NOT be blacklisted ──
    honest_id = make_node_id(bytes.fromhex(honest_env.pubkey))
    assert honest_id not in receiver.blacklist, "Honest node should remain unblacklisted"
    print("  [OK] Honest node not blacklisted")

    # ── Self-accusation should be rejected ──
    self_accuse_payload = {**fraud_proof_payload, "accused_envelope": honest_env.encode().decode()}
    self_env = MessageEnvelope(
        type=MessageType.FRAUD_PROOF,
        sender_id=honest_key.node_id,
        sender_addr=["127.0.0.1", 7777],
        payload=self_accuse_payload,
        seq=1,
    )
    self_env.seal(honest_key)
    self_receiver = FakeNode()
    self_receiver.node_id = honest_key.node_id
    await handle_fraud_proof(self_receiver, engine, self_env)
    assert honest_key.node_id not in self_receiver.blacklist
    print("  [OK] Self-accusation rejected")

    # ── Tampered accused_node_id should not matter ──
    # The handler derives accused ID from pubkey in envelope, not from field
    tampered_payload = {**fraud_proof_payload}
    tampered_payload["accused_node_id"] = honest_key.node_id
    tampered_env = MessageEnvelope(
        type=MessageType.FRAUD_PROOF,
        sender_id=verifier_key.node_id,
        sender_addr=["127.0.0.1", 7777],
        payload=tampered_payload,
        seq=1,
    )
    tampered_env.seal(verifier_key)
    tamper_receiver = FakeNode()
    await handle_fraud_proof(tamper_receiver, engine, tampered_env)
    assert honest_id not in tamper_receiver.blacklist, "Tampered accused_node_id shouldn't fool"
    assert expected_id in tamper_receiver.blacklist, "Real fraudster should still be caught"
    print("  [OK] Tampered accused_node_id field rejected - derived from pubkey")

    # ── Bounded blacklist: TTL expiry ──
    expiry_node = FakeNode()
    expiry_node.blacklist[expected_id] = 50  # expires at height 50
    expiry_node.height = 25
    assert expected_id in expiry_node.blacklist, "Should still be blacklisted before expiry"
    print("  [OK] Blacklisted before TTL expiry")

    expiry_node.height = 50
    assert not expiry_node.is_blacklisted(expected_id), "Should auto-expire at TTL boundary"
    print("  [OK] Auto-expired at TTL boundary")

    expiry_node.height = 100
    assert not expiry_node.is_blacklisted(expected_id), "Should remain expired after TTL"
    print("  [OK] Remains expired after TTL")

    # ── Fresh blacklist entry via handler stores with TTL ──
    fresh_node = FakeNode()
    fresh_node.height = 10
    await handle_fraud_proof(fresh_node, engine, proof_env)
    assert expected_id in fresh_node.blacklist
    expiry_height = fresh_node.blacklist[expected_id]
    assert expiry_height == 10 + 100, f"Expected expiry at 110, got {expiry_height}"
    print(f"  [OK] New blacklist entry expires at height {expiry_height}")

    # ── Cosine-vs-consensus override: PCA flags output, but consensus agrees ──
    override_node = FakeNode()
    override_node.height = 50
    # The FRAUD_PROOF proof_env uses request_id "test-fraud-001" with fraud_output
    # Set the cache to return the SAME vector → cosine ≈ 1.0 ≥ 0.95 → override
    override_node.commit_cache["test-fraud-001"] = (fraud_output, "mock_hash", 0.0)
    await handle_fraud_proof(override_node, engine, proof_env)
    assert not override_node.is_blacklisted(expected_id), \
        "Consensus override should prevent blacklisting despite high PCA residual"
    print("  [OK] Cosine-vs-consensus override: PCA>threshold but consensus matches - no blacklist")

    # ── Request ID binding: cache has different request_id → no override ──
    mismatch_node = FakeNode()
    mismatch_node.height = 50
    mismatch_node.commit_cache["different-request-999"] = (honest_output, "mock_hash", 0.0)
    await handle_fraud_proof(mismatch_node, engine, proof_env)
    assert mismatch_node.is_blacklisted(expected_id), \
        "Request ID mismatch should not trigger override — blacklist applies"
    print("  [OK] Request ID binding: cache for different request_id -> no override")

    # ── No cache entry at all -> fallback to PCA-only -> blacklist applies ──
    no_cache_node = FakeNode()
    no_cache_node.height = 50
    await handle_fraud_proof(no_cache_node, engine, proof_env)
    assert no_cache_node.is_blacklisted(expected_id), \
        "No cached consensus -> PCA-only check should blacklist"
    print("  [OK] No commit cache -> PCA-only fallback blacklists")

    # ── Accused_envelope request_id mismatch with proof request_id ──
    #    If the accused envelope's request_id doesn't match the proof's,
    #    the cosine check is skipped entirely.
    mismatched_payload = {**fraud_proof_payload, "request_id": "different-request-888"}
    mismatched_env = MessageEnvelope(
        type=MessageType.FRAUD_PROOF,
        sender_id=verifier_key.node_id,
        sender_addr=["127.0.0.1", 7777],
        payload=mismatched_payload,
        seq=1,
    )
    mismatched_env.seal(verifier_key)
    reqid_node = FakeNode()
    reqid_node.height = 50
    # Even if cache has the wrong request_id, the check compares
    # accused_envelope.request_id vs proof.request_id, so mismatch is caught
    # before the cache lookup even happens.
    await handle_fraud_proof(reqid_node, engine, mismatched_env)
    assert reqid_node.is_blacklisted(expected_id), \
        "Request ID mismatch between proof and accused envelope -> blacklist"
    print("  [OK] Accused_envelope request_id mismatch with proof -> cosine check skipped")

    # ── K-of-N: blacklist at M=1, slash only at M>=K ──
    k_target = NodeKey.generate()
    k_state = State()
    k_state.apply_delta(k_target.node_id, liquid_delta=1000.0, stake_delta=500.0)

    k_accuser_keys = [NodeKey.generate() for _ in range(SLASH_CORROBORATION_K)]
    k_request_id = "k-of-n-test-001"

    # Build one signed accused envelope (the accused's bad output)
    from core.hyperbolic import exp_map_zero
    k_rng = np.random.RandomState(0)
    k_v = k_rng.randn(48).astype(np.float32) * 5.0
    bad_output = exp_map_zero(k_v).tolist()
    bad_rho = 0.3
    accused_payload_k = {
        "request_id": k_request_id,
        "input_hash": "abc",
        "output": bad_output,
        "rho": bad_rho,
        "node_id": k_target.node_id,
    }
    accused_env_k = MessageEnvelope(
        type=MessageType.INFERENCE_RESULT, sender_id=k_target.node_id,
        sender_addr=["127.0.0.1", 9999], payload=accused_payload_k, seq=1,
    )
    accused_env_k.seal(k_target)

    def make_k_proof(accuser_key: NodeKey, seq: int) -> MessageEnvelope:
        p = {
            "request_id": k_request_id,
            "input": "K-of-N test content",
            "accused_output": bad_output,
            "accused_rho": bad_rho,
            "accused_node_id": k_target.node_id,
            "accused_envelope": accused_env_k.encode().decode().strip(),
            "accuser_residual": 30.0,
            "firewall_threshold": threshold,
        }
        e = MessageEnvelope(type=MessageType.FRAUD_PROOF, sender_id=accuser_key.node_id,
                            sender_addr=["127.0.0.1", 7777], payload=p, seq=seq)
        e.seal(accuser_key)
        return e

    # M=1: first accuser -> blacklist, no slash
    kn1 = FakeNode()
    kn1.height = 50
    await handle_fraud_proof(kn1, engine, make_k_proof(k_accuser_keys[0], 1), k_state)
    assert kn1.is_blacklisted(k_target.node_id), "M=1 should blacklist"
    acc = k_state.get(k_target.node_id)
    assert acc is not None and abs(acc.stake - 500.0) < 0.001, "M=1 should NOT slash"
    print(f"  [OK] K-of-N M=1: blacklisted, stake={acc.stake:.2f} (unchanged)")

    # M=K-1 (2 of 3): still no slash
    kn2 = FakeNode()
    kn2.height = 50
    for i in range(SLASH_CORROBORATION_K - 1):
        await handle_fraud_proof(kn2, engine, make_k_proof(k_accuser_keys[i], i + 1), k_state)
    kn2_stake = k_state.get(k_target.node_id).stake
    assert abs(kn2_stake - 500.0) < 0.001, f"M=K-1 should NOT slash (stake={kn2_stake})"
    print(f"  [OK] K-of-N M={SLASH_CORROBORATION_K - 1}: blacklisted, stake={kn2_stake:.2f} (unchanged)")

    # M=K (3 of 3): slash fires
    kn3 = FakeNode()
    kn3.height = 50
    for i in range(SLASH_CORROBORATION_K):
        await handle_fraud_proof(kn3, engine, make_k_proof(k_accuser_keys[i], i + 1), k_state)
    kn3_stake = k_state.get(k_target.node_id).stake
    expected_slash = 500.0 * SLASH_PERCENT
    assert abs(kn3_stake - (500.0 - expected_slash)) < 0.001, \
        f"M=K should slash {expected_slash:.2f}, got stake={kn3_stake:.2f}"
    print(f"  [OK] K-of-N M={SLASH_CORROBORATION_K}: slashed {expected_slash:.2f}, "
          f"stake={kn3_stake:.2f}")

    # Duplicate accuser (same accuser sends twice): should only count once
    kdup_state = State()
    kdup_state.apply_delta(k_target.node_id, liquid_delta=100.0, stake_delta=200.0)
    kdup_node = FakeNode()
    kdup_node.height = 50
    # Same accuser sends SLASH_CORROBORATION_K copies
    single_key = NodeKey.generate()
    for i in range(SLASH_CORROBORATION_K):
        await handle_fraud_proof(kdup_node, engine, make_k_proof(single_key, i + 1), kdup_state)
    kdup_stake = kdup_state.get(k_target.node_id).stake
    assert abs(kdup_stake - 200.0) < 0.001, \
        f"Duplicate accuser should not count as K: stake={kdup_stake:.2f}"
    print(f"  [OK] K-of-N duplicate accuser: {SLASH_CORROBORATION_K} copies from same source, "
          f"stake={kdup_stake:.2f} (unchanged)")

    # ── Two independent accusers flag the same accused output: both should count ──
    # This fails if _proof_hash includes only (request_id, accused_envelope) and
    # dedups away the second independent accuser before it reaches K-of-N logic.
    indep_state = State()
    indep_state.apply_delta(k_target.node_id, liquid_delta=100.0, stake_delta=200.0)
    indep_node = FakeNode()
    indep_node.height = 50
    # First independent accuser
    accuser_one = NodeKey.generate()
    await handle_fraud_proof(indep_node, engine, make_k_proof(accuser_one, 1), indep_state)
    assert len(indep_node.corroborations.get(k_target.node_id, {})) == 1, "First accuser should count"
    # Second independent accuser (same accused, same request, different key)
    accuser_two = NodeKey.generate()
    await handle_fraud_proof(indep_node, engine, make_k_proof(accuser_two, 1), indep_state)
    assert len(indep_node.corroborations.get(k_target.node_id, {})) == 2, \
        "Second independent accuser should NOT be deduped away"
    print(f"  [OK] Two independent accusers: {len(indep_node.corroborations.get(k_target.node_id, {}))} distinct, both counted")
    # Third (diff key) makes K=3
    accuser_three = NodeKey.generate()
    await handle_fraud_proof(indep_node, engine, make_k_proof(accuser_three, 1), indep_state)
    stake_after = indep_state.get(k_target.node_id).stake
    expected_slash = 200.0 * SLASH_PERCENT
    assert abs(stake_after - (200.0 - expected_slash)) < 0.001, \
        f"Third independent accuser should trigger slash (stake: {stake_after:.2f})"
    print(f"  [OK] Three independent accusers triggered slash: stake {stake_after:.2f}")

    # ── Same accuser relays same proof twice: should dedupe ──
    node_relay = FakeNode()
    node_relay.seen_msg_ids = set()
    node_relay.corroborations = {}
    node_relay.height = 50
    # Make a proof from a unique accuser
    relay_key = NodeKey.generate()
    relay_proof = make_k_proof(relay_key, 99)
    relay_state = State()
    relay_state.apply_delta(k_target.node_id, liquid_delta=100.0, stake_delta=200.0)

    # Send same proof twice (simulating two peers relaying the identical message)
    await handle_fraud_proof(node_relay, engine, relay_proof, relay_state)
    len_before = len(node_relay.corroborations.get(k_target.node_id, {}))
    await handle_fraud_proof(node_relay, engine, relay_proof, relay_state)
    len_after = len(node_relay.corroborations.get(k_target.node_id, {}))

    assert len_before == 1 and len_after == 1, \
        f"Same proof from same accuser deduped: {len_before}->{len_after}"
    print(f"  [OK] Same proof from same accuser deduped: {len_before} accuser(s), counted once")

    print(f"\n=== ALL 21 CHECKS PASSED ===")


if __name__ == "__main__":
    asyncio.run(run())
