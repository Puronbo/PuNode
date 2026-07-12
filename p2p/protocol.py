from enum import IntEnum
from dataclasses import dataclass, field, asdict, fields
from typing import Any, Optional
import json
import time

from config import MAX_ENVELOPE_BYTES

PROTOCOL_VERSION = 1


class MessageType(IntEnum):
    GOSSIP = 1
    BLOCK = 3
    SYNC_REQUEST = 4
    SYNC_RESPONSE = 5
    HANDSHAKE = 6
    INFERENCE_REQUEST = 7
    INFERENCE_RESULT = 8
    INFERENCE_COMMIT = 9
    FRAUD_PROOF = 10
    TX_TRANSFER = 11
    TX_STAKE = 12
    TX_UNSTAKE = 13
    TX_SLASH = 14
    TX_RELAY_REGISTER = 15
    TX_RELAY_UNREGISTER = 16
    RELAY_HEARTBEAT = 17


_SIGNED_FIELDS = ["version", "type", "sender_id", "sender_addr", "payload", "seq", "timestamp"]


def _canonical_dict(d: dict) -> dict:
    return {k: d[k] for k in sorted(d.keys()) if k != "signature"}


@dataclass
class MessageEnvelope:
    version: int = PROTOCOL_VERSION
    type: int = 0
    sender_id: int = 0
    sender_addr: list = field(default_factory=list)
    payload: Any = None
    seq: int = 0
    timestamp: float = 0.0
    pubkey: str = ""
    signature: str = ""

    @property
    def signable_bytes(self) -> bytes:
        d = _canonical_dict(asdict(self))
        return json.dumps(d, separators=(",", ":"), sort_keys=True).encode()

    def seal(self, node_key):
        self.version = PROTOCOL_VERSION
        self.timestamp = time.time()
        self.pubkey = node_key.public_key_bytes.hex()
        self.signature = node_key.sign(self.signable_bytes)

    def verify(self) -> bool:
        if self.version != PROTOCOL_VERSION:
            return False
        if not self.pubkey:
            return False
        try:
            from .crypto import NodeKey
            return NodeKey.verify(self.signable_bytes, self.signature, bytes.fromhex(self.pubkey))
        except Exception:
            return False

    def encode(self) -> bytes:
        return json.dumps(asdict(self), separators=(",", ":"), sort_keys=True).encode() + b"\n"

    @classmethod
    def decode(cls, data: bytes):
        if len(data) > MAX_ENVELOPE_BYTES:
            raise ValueError(f"Envelope too large: {len(data)} bytes")
        obj = json.loads(data.decode())
        if not isinstance(obj, dict):
            raise ValueError("Envelope root must be a dict")
        if not isinstance(obj.get("version"), int) or obj["version"] < 0:
            raise ValueError("Invalid version")
        if not isinstance(obj.get("type"), int):
            raise ValueError("Invalid type")
        if not isinstance(obj.get("sender_id"), int):
            raise ValueError("Invalid sender_id")
        if not isinstance(obj.get("sender_addr"), list):
            raise ValueError("Invalid sender_addr")
        if not isinstance(obj.get("seq"), int):
            raise ValueError("Invalid seq")
        if obj.get("payload") is not None and not isinstance(obj["payload"], (dict, list, str, int, float)):
            raise ValueError("Invalid payload type")
        return cls(**obj)
