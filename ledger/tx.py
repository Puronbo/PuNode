from dataclasses import dataclass, field, asdict
from typing import Optional

from p2p.protocol import MessageType
from p2p.crypto import NodeKey
from config import RELAY_MIN_STAKE


@dataclass
class Transaction:
    type: int
    sender: int
    nonce: int
    recipient: int = 0
    amount: float = 0.0
    fee: float = 0.0
    signature: str = ""

    def serialize(self) -> dict:
        return asdict(self)

    def signable(self) -> bytes:
        d = {k: v for k, v in asdict(self).items() if k != "signature"}
        import json
        return json.dumps(d, separators=(",", ":"), sort_keys=True).encode()

    def seal(self, node_key):
        self.signature = node_key.sign(self.signable())

    @classmethod
    def from_dict(cls, d: dict) -> "Transaction":
        if "fee" not in d:
            d["fee"] = 0.0
        return cls(**d)

    def verify_signature(self, pubkey_hex: str) -> bool:
        if not self.signature:
            return False
        try:
            return NodeKey.verify(self.signable(), self.signature, bytes.fromhex(pubkey_hex))
        except Exception:
            return False


def validate_tx(tx: Transaction, state) -> tuple[bool, str]:
    acc = state.get(tx.sender)
    if acc is None:
        return False, "Sender does not exist"
    if tx.nonce != acc.nonce:
        return False, f"Nonce mismatch: got {tx.nonce}, expected {acc.nonce}"
    if tx.amount < 0:
        return False, "Negative amount"
    if tx.fee < 0:
        return False, "Negative fee"

    if tx.type == MessageType.TX_TRANSFER:
        if acc.liquid < tx.amount + tx.fee:
            return False, f"Insufficient liquid: have {acc.liquid}, need {tx.amount} + fee {tx.fee}"
    elif tx.type == MessageType.TX_STAKE:
        if acc.liquid < tx.amount + tx.fee:
            return False, f"Insufficient liquid to stake: have {acc.liquid}, need {tx.amount} + fee {tx.fee}"
    elif tx.type == MessageType.TX_UNSTAKE:
        if acc.stake < tx.amount:
            return False, f"Insufficient stake to unstake: have {acc.stake}, need {tx.amount}"
        if acc.liquid < tx.fee:
            return False, f"Insufficient liquid for fee: have {acc.liquid}, need {tx.fee}"
    elif tx.type == MessageType.TX_SLASH:
        if acc.stake < tx.amount:
            return False, f"Insufficient stake to slash: have {acc.stake}, need {tx.amount}"
        if acc.liquid < tx.fee:
            return False, f"Insufficient liquid for fee: have {acc.liquid}, need {tx.fee}"
    elif tx.type == MessageType.TX_RELAY_REGISTER:
        if tx.amount < RELAY_MIN_STAKE:
            return False, f"Relay stake {tx.amount} below minimum {RELAY_MIN_STAKE}"
        if acc.liquid < tx.amount + tx.fee:
            return False, f"Insufficient liquid to register relay: have {acc.liquid}, need {tx.amount} + fee {tx.fee}"
    elif tx.type == MessageType.TX_RELAY_UNREGISTER:
        if acc.liquid < tx.fee:
            return False, f"Insufficient liquid for fee: have {acc.liquid}, need {tx.fee}"
    else:
        return False, f"Unknown tx type {tx.type}"

    return True, ""


def apply_tx(tx: Transaction, state):
    if tx.type == MessageType.TX_TRANSFER:
        state.apply_delta(tx.sender, liquid_delta=-(tx.amount + tx.fee), nonce_delta=1)
        state.apply_delta(tx.recipient, liquid_delta=tx.amount)
    elif tx.type == MessageType.TX_STAKE:
        state.apply_delta(tx.sender, liquid_delta=-(tx.amount + tx.fee), stake_delta=tx.amount, nonce_delta=1)
    elif tx.type == MessageType.TX_UNSTAKE:
        state.apply_delta(tx.sender, liquid_delta=(tx.amount - tx.fee), stake_delta=-tx.amount, nonce_delta=1)
    elif tx.type == MessageType.TX_SLASH:
        state.apply_delta(tx.sender, liquid_delta=-tx.fee, stake_delta=-tx.amount, nonce_delta=1)
    elif tx.type == MessageType.TX_RELAY_REGISTER:
        state.apply_delta(tx.sender, liquid_delta=-(tx.amount + tx.fee), nonce_delta=1)
        state.register_relay(tx.sender, tx.amount)
    elif tx.type == MessageType.TX_RELAY_UNREGISTER:
        amt = tx.amount if tx.amount > 0 else state.relays.get(tx.sender, 0.0)
        actual = min(amt, state.relays.get(tx.sender, 0.0))
        state.apply_delta(tx.sender, liquid_delta=(actual - tx.fee), nonce_delta=1)
        state.unregister_relay(tx.sender, actual)
    if tx.fee > 0:
        state.apply_delta(0, liquid_delta=tx.fee)
