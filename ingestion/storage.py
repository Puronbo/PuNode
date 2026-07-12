import hashlib
import json
import logging
import os
import numpy as np
from typing import Optional

from core.hyperbolic import distance
from core.vptree import VPTree

logger = logging.getLogger("Store")


class CoordinateStore:
    def __init__(self, path: str = "ingested.jsonl"):
        self.path = path
        self._items: list[dict] = []
        self._emb_cache: list[np.ndarray] = []
        self._dirty = False
        self._deferred = 0
        self._vp_index = VPTree([])
        self._load()

    def _load(self):
        if not os.path.exists(self.path):
            return
        with open(self.path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        item = json.loads(line)
                        self._items.append(item)
                        self._emb_cache.append(np.asarray(item["embedding"], dtype=np.float32))
                    except json.JSONDecodeError:
                        continue
        self._rebuild_index()
        logger.info(f"Loaded {len(self._items)} items from {self.path}")

    def _flush(self):
        if not self._dirty:
            return
        with open(self.path, "w", encoding="utf-8") as f:
            for item in self._items:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
        self._dirty = False

    def _defer_flush(self):
        class _Defer:
            def __init__(self, store):
                self._store = store
            def __enter__(self):
                self._store._deferred += 1
                return self
            def __exit__(self, *args):
                self._store._deferred -= 1
                if self._store._deferred == 0:
                    self._store._flush()
                    self._store._rebuild_index()
        return _Defer(self)

    def store(self, text: str, embedding: list[float], rho: float, metadata: dict) -> str:
        content_hash = hashlib.sha256(text.encode()).hexdigest()
        for item in self._items:
            if item.get("hash") == content_hash:
                return content_hash
        embedding_compact = [round(v, 6) for v in embedding]
        item = {
            "hash": content_hash,
            "text": text[:50000],
            "embedding": embedding_compact,
            "rho": round(rho, 6),
            "metadata": metadata,
        }
        self._items.append(item)
        self._emb_cache.append(np.asarray(embedding_compact, dtype=np.float32))
        self._dirty = True
        if self._deferred == 0 and len(self._items) % 10 == 0:
            self._flush()
        if self._deferred == 0:
            self._rebuild_index()
        return content_hash

    def flush(self):
        self._flush()

    def _rebuild_index(self):
        if self._items:
            self._vp_index = VPTree([c for c in self._emb_cache])
        else:
            self._vp_index = VPTree([])

    def nearest(self, query: list[float], k: int = 10) -> list[dict]:
        if not self._items:
            return []
        q = np.asarray(query, dtype=np.float32)
        vp_results = self._vp_index.nearest(q, k=k)
        if not vp_results:
            return []
        return [
            {k2: v2 for k2, v2 in self._items[idx].items() if k2 != "embedding"}
            | {"distance": round(d, 6)}
            for d, idx in vp_results
        ]

    def count(self) -> int:
        return len(self._items)

    def all_embeddings(self) -> list[tuple[str, np.ndarray]]:
        return [(item["hash"], self._emb_cache[i]) for i, item in enumerate(self._items)]
