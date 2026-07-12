from dataclasses import dataclass, field, asdict


@dataclass
class Account:
    address: int
    nonce: int = 0
    liquid: float = 0.0
    stake: float = 0.0

    @property
    def total(self) -> float:
        return self.liquid + self.stake

    def serialize(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Account":
        return cls(**d)
