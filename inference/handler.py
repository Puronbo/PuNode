import hashlib
import logging
import time

from .protocol import InferenceResult

logger = logging.getLogger("InferenceHandler")


class InferenceHandler:
    def __init__(self, embedder):
        self.embedder = embedder

    def compute(self, input_str: str, node_id: int) -> InferenceResult:
        h = hashlib.sha256(input_str.encode()).hexdigest()
        output = self.embedder.embed(input_str)
        rho = self.embedder.rho(input_str)
        return InferenceResult(
            request_id="",
            input_hash=h,
            output=output,
            rho=rho,
            node_id=node_id,
        )
