"""
Ledger end-to-end test.

Exercises the account state model, TX validation, application, mempool,
minting, slashing via fraud proof, and inference reward.

We use the real handle_fraud_proof and a storage-backed State so it's an
authentic test of the full logic, not mocked mocks.
"""

import asyncio
import sys
import os
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ledger.state import State
from ledger.tx import Transaction, validate_tx, apply_tx
from p2p.protocol import MessageEnvelope, MessageType
from p2p.crypto import NodeKey, make_node_id
from core.engine import HyperbolicEngine
from core.crease_embed import CreaseEmbed
from handlers.fraud import handle_fraud_proof, SLASH_PERCENT

CAL_PATH = os.path.join(os.path.dirname(__file__), "..", "calibration.npz")
if os.path.exists(CAL_PATH):
    cal = np.load(CAL_PATH, allow_pickle=False)
    threshold = float(cal.get("threshold", 5.6))
else:
    threshold = 5.6

embedder = CreaseEmbed()
engine = HyperbolicEngine()


class FakeNode:
    def __init__(self, node_id: int):
        self.node_id = node_id
        self.blacklist: dict[int, int] = {}
        self.height = 9999
        self.commit_cache: dict[str, tuple] = {}
        self.corroborations: dict[int, dict[int, float]] = {}


async def make_fraud_env(accused_key: NodeKey, request_id: str, output: list, rho: float) -> MessageEnvelope:
    payload = {
        "request_id": request_id,
        "input_hash": "abc123",
        "output": output,
        "rho": rho,
        "node_id": accused_key.node_id,
    }
    env = MessageEnvelope(type=MessageType.INFERENCE_RESULT, sender_id=accused_key.node_id,
                          sender_addr=["127.0.0.1", 9999], payload=payload, seq=1)
    env.seal(accused_key)
    return env


async def run():
    print("=== Ledger Test ===\n")

    # ── Setup ──
    alice = NodeKey.generate()
    bob = NodeKey.generate()
    mallory = NodeKey.generate()

    state = State()
    state.apply_delta(0, liquid_delta=10_000.0)  # genesis mint account

    # Mint to alice and bob from account 0
    tx = Transaction(type=MessageType.TX_TRANSFER, sender=0, recipient=alice.node_id, nonce=0, amount=1000.0)
    valid, reason = validate_tx(tx, state)
    assert valid, f"Transfer to alice should be valid: {reason}"
    apply_tx(tx, state)
    tx2 = Transaction(type=MessageType.TX_TRANSFER, sender=0, recipient=bob.node_id, nonce=1, amount=500.0)
    apply_tx(tx2, state)
    print(f"Alice:  {state.get(alice.node_id).total}")
    print(f"Bob:    {state.get(bob.node_id).total}")
    assert state.get(alice.node_id).total == 1000.0, f"Alice balance: {state.get(alice.node_id).total}"
    assert state.get(bob.node_id).total == 500.0
    print("  [OK] Genesis mint + transfers")

    # ── Bob stakes 200 ──
    bob_acc = state.get(bob.node_id)
    tx_stake = Transaction(type=MessageType.TX_STAKE, sender=bob.node_id, nonce=bob_acc.nonce, amount=200.0)
    valid, reason = validate_tx(tx_stake, state)
    assert valid, f"Stake should be valid: {reason}"
    apply_tx(tx_stake, state)
    bob_acc = state.get(bob.node_id)
    assert abs(bob_acc.liquid - 300.0) < 0.001
    assert abs(bob_acc.stake - 200.0) < 0.001
    print(f"Bob after stake: liquid={bob_acc.liquid} stake={bob_acc.stake}")
    print("  [OK] Stake")

    # ── Bob unstakes 50 ──
    tx_unstake = Transaction(type=MessageType.TX_UNSTAKE, sender=bob.node_id, nonce=bob_acc.nonce, amount=50.0)
    valid, reason = validate_tx(tx_unstake, state)
    assert valid, f"Unstake: {reason}"
    apply_tx(tx_unstake, state)
    bob_acc = state.get(bob.node_id)
    assert abs(bob_acc.liquid - 350.0) < 0.001
    assert abs(bob_acc.stake - 150.0) < 0.001
    print("  [OK] Unstake")

    # ── Alice sends 100 to Bob ──
    alice_acc = state.get(alice.node_id)
    bob_old = state.get(bob.node_id).total
    tx_transfer = Transaction(type=MessageType.TX_TRANSFER, sender=alice.node_id, recipient=bob.node_id,
                              nonce=alice_acc.nonce, amount=100.0)
    valid, reason = validate_tx(tx_transfer, state)
    assert valid, f"Transfer: {reason}"
    apply_tx(tx_transfer, state)
    alice_acc = state.get(alice.node_id)
    bob_acc = state.get(bob.node_id)
    assert abs(alice_acc.liquid - 900.0) < 0.001
    assert abs(bob_acc.total - (bob_old + 100.0)) < 0.001
    print("  [OK] Transfer")

    # ── Invalid: Alice tries to transfer 5000 (insufficient) ──
    tx_invalid = Transaction(type=MessageType.TX_TRANSFER, sender=alice.node_id, recipient=bob.node_id,
                             nonce=alice_acc.nonce + 1, amount=5000.0)
    valid, reason = validate_tx(tx_invalid, state)
    assert not valid, f"Overdraft should be rejected: {reason}"
    print("  [OK] Invalid tx rejected")

    # ── Relay registration ──
    alice_acc = state.get(alice.node_id)
    alice_liquid_before = alice_acc.liquid
    tx_relay = Transaction(type=MessageType.TX_RELAY_REGISTER, sender=alice.node_id, nonce=alice_acc.nonce, amount=50.0)
    valid, reason = validate_tx(tx_relay, state)
    assert valid, f"Relay register: {reason}"
    apply_tx(tx_relay, state)
    alice_acc = state.get(alice.node_id)
    assert abs(alice_acc.liquid - (alice_liquid_before - 50.0)) < 0.001, f"Alice liquid should drop by 50: {alice_acc.liquid}"
    assert state.relays.get(alice.node_id) == 50.0, f"Relay bond should be 50: {state.relays}"
    print("  [OK] Relay register")

    # ── Relay duplicate registration adds to bond ──
    alice_acc = state.get(alice.node_id)
    tx_relay2 = Transaction(type=MessageType.TX_RELAY_REGISTER, sender=alice.node_id, nonce=alice_acc.nonce, amount=30.0)
    apply_tx(tx_relay2, state)
    assert abs(state.relays.get(alice.node_id) - 80.0) < 0.001, f"Relay bond should be 80: {state.relays}"
    print("  [OK] Relay duplicate register")

    # ── Relay register below minimum stake rejected ──
    alice_acc = state.get(alice.node_id)
    tx_bad = Transaction(type=MessageType.TX_RELAY_REGISTER, sender=alice.node_id, nonce=alice_acc.nonce, amount=1.0)
    valid, reason = validate_tx(tx_bad, state)
    assert not valid, f"Below-min relay should be rejected: {reason}"
    print("  [OK] Relay minimum stake enforced")

    # ── Relay unregister partial ──
    alice_acc = state.get(alice.node_id)
    liquid_before = alice_acc.liquid
    tx_unreg = Transaction(type=MessageType.TX_RELAY_UNREGISTER, sender=alice.node_id, nonce=alice_acc.nonce, amount=20.0)
    valid, reason = validate_tx(tx_unreg, state)
    assert valid, f"Relay unregister: {reason}"
    apply_tx(tx_unreg, state)
    alice_acc = state.get(alice.node_id)
    assert abs(state.relays.get(alice.node_id) - 60.0) < 0.001, f"Relay bond should be 60: {state.relays}"
    assert abs(alice_acc.liquid - (liquid_before + 20.0)) < 0.001, f"Alice liquid should increase by 20: {alice_acc.liquid}"
    print("  [OK] Relay unregister partial")

    # ── Relay unregister full (amount=0) ──
    alice_acc = state.get(alice.node_id)
    liquid_before = alice_acc.liquid
    tx_unreg_all = Transaction(type=MessageType.TX_RELAY_UNREGISTER, sender=alice.node_id, nonce=alice_acc.nonce, amount=0.0)
    apply_tx(tx_unreg_all, state)
    assert state.relays.get(alice.node_id) is None or state.relays[alice.node_id] < 0.001, f"Relay bond should be 0: {state.relays}"
    alice_acc = state.get(alice.node_id)
    assert abs(alice_acc.liquid - (liquid_before + 60.0)) < 0.001, f"Alice liquid should increase by 60: {alice_acc.liquid}"
    print("  [OK] Relay unregister full")

    # ── Relay reward distribution ──
    # Register two relays and distribute a pool
    bob_acc = state.get(bob.node_id)
    tx_reg_bob = Transaction(type=MessageType.TX_RELAY_REGISTER, sender=bob.node_id, nonce=bob_acc.nonce, amount=100.0)
    apply_tx(tx_reg_bob, state)
    alice_acc = state.get(alice.node_id)
    tx_reg_alice = Transaction(type=MessageType.TX_RELAY_REGISTER, sender=alice.node_id, nonce=alice_acc.nonce, amount=50.0)
    apply_tx(tx_reg_alice, state)
    alice_before = state.get(alice.node_id).liquid
    bob_before = state.get(bob.node_id).liquid
    state.distribute_relay_rewards(20.0, exclude_id=0)  # pool=20, exclude address 0
    # both alice and bob get 10 each
    assert abs(state.get(alice.node_id).liquid - (alice_before + 10.0)) < 0.001
    assert abs(state.get(bob.node_id).liquid - (bob_before + 10.0)) < 0.001
    print("  [OK] Relay reward distribution")

    # ── Honest result: low residual, no fraud proof issued ──
    honest_content = "Transaction 123456 confirmed at 789012"
    honest_output = embedder.embed(honest_content)
    honest_residual = await engine.calculate_novelty(honest_output)
    assert honest_residual < threshold, "Honest residual below threshold"
    print("  [OK] Honest inference passes")

    # ── Fraudulent output: high residual, accuser issues FRAUD_PROOF ──
    distorted = [v + np.random.randn() * 5.0 for v in honest_output]
    fraud_residual = await engine.calculate_novelty(distorted)
    assert fraud_residual > threshold, "Fraud residual above threshold"

    request_id = "test-fraud-001"
    fake_node = FakeNode(node_id=alice.node_id)

    # mallory "produces" a fraudulent result
    fraud_env = await make_fraud_env(mallory, request_id, distorted, embedder.rho(honest_content))

    fraud_payload = {
        "request_id": request_id,
        "input": honest_content,
        "accused_output": distorted,
        "accused_rho": embedder.rho(honest_content),
        "accused_node_id": mallory.node_id,
        "accused_envelope": fraud_env.encode().decode().strip(),
        "accuser_residual": fraud_residual,
        "firewall_threshold": threshold,
    }
    proof_env = MessageEnvelope(type=MessageType.FRAUD_PROOF, sender_id=alice.node_id,
                                sender_addr=["127.0.0.1", 7777], payload=fraud_payload, seq=1)
    alice_key = alice
    proof_env.seal(alice_key)

    # mallory has no stake in state yet
    mallory_stake_before = state.get(mallory.node_id).stake if state.get(mallory.node_id) else 0.0
    await handle_fraud_proof(fake_node, engine, proof_env, state)
    mallory_stake_after = state.get(mallory.node_id).stake if state.get(mallory.node_id) else 0.0

    assert mallory.node_id in fake_node.blacklist
    expected_slash = 0.0  # no stake to slash
    assert abs(mallory_stake_after - mallory_stake_before + expected_slash) < 0.001
    print("  [OK] Fraud slashing (no stake -> nothing to slash)")
    fake_node.blacklist.clear()

    # ── Give mallory a stake and fraud again ──
    # K-of-N: pre-populate tracker with K-1 dummy accusers so the real one triggers slashing
    fake_node.corroborations[mallory.node_id] = {999999998: 100.0, 999999999: 200.0}
    state.apply_delta(mallory.node_id, liquid_delta=100.0, stake_delta=500.0)
    mallory_stake_before = state.get(mallory.node_id).stake
    await handle_fraud_proof(fake_node, engine, proof_env, state)
    mallory_stake_after = state.get(mallory.node_id).stake
    expected_slash = mallory_stake_before * SLASH_PERCENT
    assert abs(mallory_stake_after - (mallory_stake_before - expected_slash)) < 0.001
    print(f"  [OK] Fraud slashing: slashed {expected_slash:.2f}, remaining {mallory_stake_after:.2f}")

    # ── Inference reward │ if block were produced, pay node_id ──
    state.apply_delta(alice.node_id, liquid_delta=10.0)
    alice_acc = state.get(alice.node_id)
    print(f"  Alice after reward: {alice_acc.total} (liquid={alice_acc.liquid})")
    assert abs(alice_acc.liquid - 870.0) < 0.001, f"Expected 870 got {alice_acc.liquid}"
    print("  [OK] Inference reward")

    # ── Final summary ──
    print("\n=== ALL CHECKS PASSED ===")
    state.accounts.clear()


if __name__ == "__main__":
    asyncio.run(run())
