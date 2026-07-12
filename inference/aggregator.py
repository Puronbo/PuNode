import hashlib
import logging
import numpy as np
from collections import defaultdict

import config
from config import QUORUM, SIMILARITY_THRESHOLD

from .protocol import InferenceResult, InferenceCommit
from core.hyperbolic import distance, gyro_mean

logger = logging.getLogger("Aggregator")


class InferenceAggregator:
    def __init__(self, quorum: int = QUORUM, similarity_threshold: float = SIMILARITY_THRESHOLD):
        self.quorum = quorum
        self.similarity_threshold = similarity_threshold
        self._pending: dict[str, list[InferenceResult]] = defaultdict(list)

    def add_result(self, result: InferenceResult) -> InferenceCommit | None:
        req_id = result.request_id
        self._pending[req_id].append(result)
        results = self._pending[req_id]
        if len(results) < self.quorum:
            return None
        commit = self._try_consensus(results)
        if commit is not None:
            del self._pending[req_id]
        return commit

    def _try_consensus(self, results: list[InferenceResult]) -> InferenceCommit | None:
        n = len(results)
        vectors = [np.array(r.output, dtype=np.float32) for r in results]
        dist_matrix = np.zeros((n, n), dtype=np.float32)
        for i in range(n):
            for j in range(i + 1, n):
                d = distance(vectors[i], vectors[j])
                dist_matrix[i, j] = d
                dist_matrix[j, i] = d
        cluster_sizes = (dist_matrix < self.similarity_threshold).sum(axis=1)
        best_idx = int(np.argmax(cluster_sizes))
        if cluster_sizes[best_idx] < self.quorum:
            return None
        in_cluster = dist_matrix[best_idx] < self.similarity_threshold
        cluster_vectors = [vectors[i] for i in range(n) if in_cluster[i]]
        center = gyro_mean(cluster_vectors)
        consensus_vector = center.tolist()
        in_cluster_results = [results[i] for i in range(n) if in_cluster[i]]
        raw = ",".join(
            hashlib.sha256(str(r.output).encode()).hexdigest()
            for r in in_cluster_results
        )
        block_hash = hashlib.sha256(raw.encode()).hexdigest()
        logger.info(
            f"Consensus for {results[0].request_id}: "
            f"{int(cluster_sizes[best_idx])}/{n} nodes agreed"
        )
        return InferenceCommit(
            request_id=results[0].request_id,
            results=[r.serialize() for r in in_cluster_results],
            consensus_vector=consensus_vector,
            block_hash=block_hash,
        )
