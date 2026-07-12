import numpy as np
from .hyperbolic import distance


class VPTree:
    def __init__(self, points: list[np.ndarray], leaf_size: int = 20):
        self.leaf_size = leaf_size
        if not points:
            self._items = []
            self._root = None
        else:
            self._items = [np.asarray(p, dtype=np.float32) for p in points]
            indices = np.array(range(len(points)), dtype=np.int32)
            self._root = self._build(indices)

    def _dist(self, i: int, j: int) -> float:
        return distance(self._items[i], self._items[j])

    def _build(self, indices: np.ndarray) -> dict | None:
        n = len(indices)
        if n == 0:
            return None
        if n <= self.leaf_size:
            return {"t": "l", "ix": indices.copy()}
        vp_idx = int(indices[0])
        rest = indices[1:]
        if len(rest) == 0:
            return {"t": "l", "ix": indices.copy()}
        dists = np.array([self._dist(vp_idx, int(i)) for i in rest], dtype=np.float64)
        median = float(np.median(dists))
        left_mask = dists <= median
        left_ix = np.concatenate([[vp_idx], rest[left_mask]])
        right_ix = rest[~left_mask]
        return {
            "t": "n", "vp": vp_idx, "m": median,
            "l": self._build(left_ix),
            "r": self._build(right_ix),
        }

    def _push_result(self, results: list, d: float, idx: int, k: int) -> float:
        results.append((d, idx))
        results.sort(key=lambda x: x[0])
        if len(results) > k:
            del results[-1]
        return results[-1][0] if len(results) == k else results[-1][0] if results else float("inf")

    def nearest(self, query: np.ndarray, k: int = 10) -> list[tuple[float, int]]:
        if self._root is None or not self._items:
            return []
        q = np.asarray(query, dtype=np.float32)
        results: list[tuple[float, int]] = []
        self._search(self._root, q, results, k)
        results.sort(key=lambda x: x[0])
        return results[:k]

    def _search(self, node: dict | None, q: np.ndarray,
                results: list, k: int):
        if node is None:
            return
        if node["t"] == "l":
            for i in node["ix"]:
                d = distance(self._items[int(i)], q)
                if len(results) < k or d < results[-1][0]:
                    self._push_result(results, d, int(i), k)
            return
        vp = self._items[node["vp"]]
        d = distance(vp, q)
        if len(results) < k or d < results[-1][0]:
            self._push_result(results, d, node["vp"], k)
        median = node["m"]
        tau = results[-1][0] if results else float("inf")
        if d - tau <= median:
            self._search(node["l"], q, results, k)
            tau = results[-1][0] if results else float("inf")
        if d + tau >= median:
            self._search(node["r"], q, results, k)
