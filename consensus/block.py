import hashlib
import json
from dataclasses import dataclass, field, asdict, fields
from typing import Optional


@dataclass
class Block:
    index: int
    content: str
    parent_hash: str
    timestamp: float
    nonce: int = 0
    miner_id: int = 0
    miner_pubkey: str = ""
    rho: float = 0.0
    tx_data: list[dict] = field(default_factory=list)
    block_hash: str = ""
    signature: str = ""

    def _hashable(self) -> dict:
        return {f.name: getattr(self, f.name) for f in fields(self) if f.name not in ("block_hash", "signature")}

    def compute_hash(self) -> str:
        raw = json.dumps(self._hashable(), separators=(',', ':'), sort_keys=True)
        return hashlib.sha256(raw.encode()).hexdigest()

    def finalize(self, node_key=None):
        if node_key is not None:
            self.miner_pubkey = node_key.public_key_bytes.hex()
        self.block_hash = self.compute_hash()
        if node_key is not None:
            self.signature = node_key.sign(self.block_hash.encode())

    def verify_signature(self) -> bool:
        if not self.signature or not self.miner_pubkey:
            return False
        from p2p.crypto import NodeKey
        return NodeKey.verify(
            self.block_hash.encode(),
            self.signature,
            bytes.fromhex(self.miner_pubkey)
        )

    def serialize(self) -> dict:
        return asdict(self)

    @classmethod
    def genesis(cls, content="Crease genesis") -> "Block":
        b = cls(index=0, content=content, parent_hash="0" * 64, timestamp=0.0, nonce=0, miner_id=0, rho=1.0)
        b.block_hash = b.compute_hash()
        return b

    @classmethod
    def from_dict(cls, d: dict) -> "Block":
        if "hash" in d:
            d["block_hash"] = d.pop("hash")
        if "tx_data" not in d:
            d["tx_data"] = []
        if "miner_pubkey" not in d:
            d["miner_pubkey"] = ""
        return cls(**d)
