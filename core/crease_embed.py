import hashlib
import numpy as np
from .hyperbolic import exp_map_zero, distance

EMBED_DIM = 48
TANGENT_STD = 0.10


class CreaseEmbed:
    def __init__(self, weights_path=None, dims=None, seed_bytes=None):
        pass

    def embed(self, content: str) -> list:
        seed = hashlib.sha256(content.encode()).digest()
        rng = np.random.RandomState(int.from_bytes(seed[:4], "big"))
        v = rng.randn(EMBED_DIM).astype(np.float32) * TANGENT_STD
        p = exp_map_zero(v)
        return p.tolist()

    def rho(self, content: str) -> float:
        p = self.embed(content)
        p_arr = np.asarray(p, dtype=np.float32)
        d = distance(np.zeros(EMBED_DIM, dtype=np.float32), p_arr)
        return 1.0 / (1.0 + d)

    def save(self, path: str):
        pass
