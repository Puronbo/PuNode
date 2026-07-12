import time
import logging
from typing import Optional

import config
from config import TARGET_RHO, MAX_NONCE, VALIDATORS_ENABLED, VALIDATORS

from .block import Block

logger = logging.getLogger("Miner")


class CreaseMiner:
    def __init__(self, embedder, target_rho: float = TARGET_RHO, max_nonce: int = MAX_NONCE):
        self.embedder = embedder
        self.target_rho = target_rho
        self.max_nonce = max_nonce

    def mine_block(self, parent: Block, content_template: str, miner_id: int, node_key=None) -> Optional[Block]:
        if VALIDATORS_ENABLED and node_key is not None:
            pk = node_key.public_key_bytes.hex()
            if pk not in VALIDATORS:
                logger.warning(f"Skipping mine: {pk} is not a registered validator")
                return None
        for nonce in range(self.max_nonce):
            candidate = Block(
                index=parent.index + 1,
                content=f"{content_template}:{nonce}",
                parent_hash=parent.block_hash,
                timestamp=time.time(),
                nonce=nonce,
                miner_id=miner_id,
            )
            rho = self.embedder.rho(candidate.content)
            if rho >= self.target_rho:
                candidate.rho = rho
                candidate.finalize(node_key)
                logger.info(f"Mined block #{candidate.index} rho={rho:.4f} nonce={nonce}")
                return candidate
        return None
