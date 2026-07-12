import logging

logger = logging.getLogger("SemanticHandler")


class SemanticHandler:
    def __init__(self, engine, threshold: float):
        self.engine = engine
        self.threshold = threshold

    async def handle(self, packet):
        if not packet.is_valid:
            return
        # FIX: engine.calculate_novelty is async — must be awaited, or this
        # compares a coroutine object to a float and raises TypeError.
        residual = await self.engine.calculate_novelty(packet.vector)
        packet.pca_residual = residual
        if residual > self.threshold:
            packet.is_valid = False
            packet.reason = f"Novelty Panic: {residual:.4f} > {self.threshold}"
