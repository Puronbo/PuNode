import asyncio
import numpy as np
from .hyperbolic import distance

EMBED_DIM = 48


class HyperbolicEngine:
    def __init__(self, components=None):
        pass

    async def calculate_novelty(self, vector) -> float:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._sync_calc, vector)

    def _sync_calc(self, vector) -> float:
        v = np.asarray(vector, dtype=np.float32)
        origin = np.zeros(EMBED_DIM, dtype=np.float32)
        return distance(origin, v)
