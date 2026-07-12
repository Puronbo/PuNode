from dataclasses import dataclass, field


@dataclass
class UnifiedPacket:
    raw_content: str
    vector: list = field(default_factory=list)
    is_valid: bool = True
    reason: str = ""
    pca_residual: float = 0.0
    poincare_coords: list = field(default_factory=lambda: [0.0, 0.0])
