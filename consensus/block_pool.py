import logging
from typing import Optional

from .block import Block

logger = logging.getLogger("BlockPool")


class BlockPool:
    def __init__(self):
        self._blocks: dict[str, Block] = {}

    def add(self, block: Block):
        self._blocks[block.block_hash] = block

    def get(self, block_hash: str) -> Optional[Block]:
        return self._blocks.get(block_hash)

    def has(self, block_hash: str) -> bool:
        return block_hash in self._blocks

    def get_branch(self, tip_hash: str) -> list[Block]:
        branch = []
        h = tip_hash
        while h and h != "0" * 64:
            b = self._blocks.get(h)
            if b is None:
                return []
            branch.append(b)
            h = b.parent_hash
        return list(reversed(branch))

    def find_tips(self) -> list[str]:
        children = {b.parent_hash for b in self._blocks.values()}
        return [h for h in self._blocks if h not in children and h != "0" * 64]

    def find_common_ancestor(self, hash_a: str, hash_b: str) -> Optional[int]:
        branch_a = self.get_branch(hash_a)
        branch_b = self.get_branch(hash_b)
        if not branch_a or not branch_b:
            return None
        for a, b in zip(branch_a, branch_b):
            if a.block_hash != b.block_hash:
                return a.index - 1
        return min(branch_a[-1].index, branch_b[-1].index)

    def prune(self, current_height: int, max_depth: int):
        keep_min = max(0, current_height - max_depth)
        keep_max = current_height + max_depth
        to_remove = [h for h, b in self._blocks.items() if b.index < keep_min or b.index > keep_max]
        for h in to_remove:
            del self._blocks[h]
        if to_remove:
            logger.info(f"Pruned {len(to_remove)} blocks from pool (window {keep_min}-{keep_max})")

    def all_blocks(self) -> list[Block]:
        return list(self._blocks.values())

    def serialize_pool(self) -> dict:
        return {h: b.serialize() for h, b in self._blocks.items()}

    def deserialize_pool(self, data: dict):
        self._blocks = {h: Block.from_dict(d) for h, d in data.items()}
