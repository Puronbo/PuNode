import hashlib
import logging
import numpy as np
from typing import Optional

from core.hyperbolic import exp_map_zero, distance

logger = logging.getLogger("SemanticEmbed")

EMBED_DIM = 48
PROJECTION_SEED = 42


class SemanticEmbedder:
    """Content embedder using sentence-transformers with deterministic projection to B^48.

    Falls back to CreaseEmbed if sentence-transformers is unavailable.
    Uses a fixed random projection (384 -> 48) seeded for reproducibility,
    then maps the result into the Poincare ball via p = v / (1 + ||v||).
    """

    def __init__(self, model_name: str = "all-MiniLM-L6-v2",
                 dim: int = EMBED_DIM,
                 fallback_on_import_error: bool = True):
        self.dim = dim
        self.model_name = model_name
        self._fallback = fallback_on_import_error
        self._model = None
        self._proj = None
        self._cache: dict[str, np.ndarray] = {}

    def _lazy_init(self):
        if self._proj is not None:
            return True
        try:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(self.model_name)
            rng = np.random.RandomState(PROJECTION_SEED)
            model_dim = getattr(self._model, "get_embedding_dimension", self._model.get_sentence_embedding_dimension)()
            proj = rng.randn(model_dim, self.dim).astype(np.float32)
            self._proj = proj / np.linalg.norm(proj, axis=0, keepdims=True)
            logger.info(f"SemanticEmbedder: model={self.model_name} {model_dim}->{self.dim}")
            return True
        except ImportError:
            if self._fallback:
                logger.warning("sentence-transformers not available, using CreaseEmbed fallback")
                return False
            raise

    def embed(self, content: str) -> list:
        if content in self._cache:
            return self._cache[content].tolist()
        if not self._lazy_init():
            from core.crease_embed import CreaseEmbed
            return CreaseEmbed().embed(content)
        vec = self._model.encode(content, normalize_embeddings=True)
        proj = vec.astype(np.float32) @ self._proj
        norm = np.linalg.norm(proj)
        point = proj / (1.0 + norm)
        self._cache[content] = point
        return point.tolist()

    def rho(self, content: str) -> float:
        p = np.asarray(self.embed(content), dtype=np.float32)
        d = float(distance(np.zeros(self.dim, dtype=np.float32), p))
        return 1.0 / (1.0 + d)
