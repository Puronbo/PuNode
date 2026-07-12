from dataclasses import dataclass, field, asdict
from typing import Optional


@dataclass
class InferenceRequest:
    request_id: str
    input: str
    layers: int = -1

    def serialize(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "InferenceRequest":
        return cls(**d)


@dataclass
class InferenceResult:
    request_id: str
    input_hash: str
    output: list
    rho: float
    node_id: int

    def serialize(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "InferenceResult":
        return cls(**d)


@dataclass
class InferenceCommit:
    request_id: str
    results: list
    consensus_vector: list
    block_hash: str = ""

    def serialize(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "InferenceCommit":
        return cls(**d)
