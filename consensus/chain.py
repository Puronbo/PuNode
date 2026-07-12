import json
import os
import copy
import logging
from typing import Optional

from config import BLOCK_REWARD, MAX_REORG_DEPTH, MAX_BLOCK_TXS, RHO_TOLERANCE, GENESIS_TARGET_RHO, VALIDATORS_ENABLED, VALIDATORS, RELAY_POOL_FRACTION

from .block import Block
from .block_pool import BlockPool
from ledger.state import StagingState
from ledger.tx import Transaction, validate_tx, apply_tx

logger = logging.getLogger("Chain")


class Chain:
    def __init__(self, embedder):
        self.embedder = embedder
        genesis = Block.genesis()
        self.block_pool = BlockPool()
        self.block_pool.add(genesis)
        self.blocks: dict[int, Block] = {0: genesis}
        self.snapshots: dict[int, "State"] = {}
        self.tip_hash: str = genesis.block_hash
        self.height: int = 0

    @property
    def tip(self) -> Block:
        return self.block_pool.get(self.tip_hash) or self.blocks[self.height]

    @property
    def cumulative_rho(self) -> float:
        return sum(b.rho for b in self.blocks.values())

    def has_block(self, block_hash: str) -> bool:
        return self.block_pool.has(block_hash)

    def get_block(self, block_hash: str) -> Optional[Block]:
        return self.block_pool.get(block_hash)

    def _validate_block(self, block: Block) -> bool:
        if block.block_hash != block.compute_hash():
            logger.warning(f"Block #{block.index} hash mismatch")
            return False
        if block.index > 0 and not block.verify_signature():
            logger.warning(f"Block #{block.index} signature verification failed")
            return False
        if VALIDATORS_ENABLED and block.index > 0:
            if block.miner_pubkey not in VALIDATORS:
                logger.warning(f"Block #{block.index} miner {block.miner_pubkey[:16]} not in validator set")
                return False
        if len(block.tx_data) > MAX_BLOCK_TXS:
            logger.warning(f"Block #{block.index} exceeds max TX count ({len(block.tx_data)} > {MAX_BLOCK_TXS})")
            return False
        rho = self.embedder.rho(block.content)
        if abs(rho - block.rho) > RHO_TOLERANCE:
            logger.warning(f"Block #{block.index} rho mismatch {rho:.4f} != {block.rho:.4f}")
            return False
        return True

    def add_block(self, block: Block, state: "State" = None,
                  replay_txs: bool = True, mempool=None) -> bool:
        if not self._validate_block(block):
            return False
        self.block_pool.add(block)
        if block.parent_hash != self.tip_hash:
            return False
        if block.index != self.height + 1:
            logger.warning(f"Block #{block.index} index mismatch (expected {self.height + 1})")
            return False
        self.blocks[block.index] = block
        self.height = block.index
        self.tip_hash = block.block_hash
        if state is not None:
            if 0 not in self.snapshots:
                self.snapshots[0] = copy.deepcopy(state)
            if replay_txs:
                try:
                    self._apply_block_txs(block, state, mempool)
                except ValueError as e:
                    logger.warning(f"Block #{block.index} TX application failed: {e}")
                    # Roll back canonical addition
                    self.blocks.pop(block.index, None)
                    self.height = block.index - 1
                    self.tip_hash = self.blocks[self.height].block_hash if self.height >= 0 else "0" * 64
                    return False
            # Record gravity from block content for proximity-weighted relay rewards
            state.record_gravity(self.embedder.embed(block.content))
            miner_reward = BLOCK_REWARD * (1.0 - RELAY_POOL_FRACTION)
            relay_pool = BLOCK_REWARD * RELAY_POOL_FRACTION
            state.apply_delta(block.miner_id, liquid_delta=miner_reward)
            state.distribute_relay_rewards(relay_pool, exclude_id=block.miner_id)
            self.snapshots[block.index] = copy.deepcopy(state)
        logger.info(f"Added block #{block.index} (rho={block.rho:.4f}) to canonical chain")
        self.block_pool.prune(self.height, MAX_REORG_DEPTH)
        return True

    def _apply_block_txs(self, block: Block, state: "State", mempool=None):
        if not block.tx_data:
            return
        staged = StagingState(state)
        for tx_data in block.tx_data:
            tx = Transaction.from_dict(tx_data)
            valid, reason = validate_tx(tx, staged)
            if not valid:
                raise ValueError(f"Block #{block.index} contains invalid TX: {reason}")
            apply_tx(tx, staged)
        staged.commit()

    def try_reorg(self, state: "State", mempool) -> bool:
        for tip_hash in self.block_pool.find_tips():
            if tip_hash == self.tip_hash:
                continue
            if self.reorg_to(tip_hash, state, mempool):
                return True
        self.block_pool.prune(self.height, MAX_REORG_DEPTH)
        return False

    def reorg_to(self, new_tip_hash: str, state: "State", mempool) -> bool:
        new_branch = self.block_pool.get_branch(new_tip_hash)
        if not new_branch:
            return False
        new_tip = new_branch[-1]
        if new_tip.index > self.height + MAX_REORG_DEPTH:
            return False
        # Compare cumulative rho
        new_rho = sum(b.rho for b in new_branch)
        old_rho = sum(b.rho for b in self.blocks.values())
        if new_rho < old_rho:
            return False
        if new_rho == old_rho and new_tip.block_hash >= self.tip_hash:
            return False
        # Find fork height
        fork_height = -1
        for i, b in enumerate(new_branch):
            canonical = self.blocks.get(i)
            if canonical is None or canonical.block_hash != b.block_hash:
                break
            fork_height = i
        if fork_height < 0:
            return False
        # Collect orphaned TXs from losing branch
        orphaned_tx_data = []
        for h in range(fork_height + 1, self.height + 1):
            b = self.blocks.get(h)
            if b:
                orphaned_tx_data.extend(b.tx_data)
        # Restore state to fork point
        snap = self.snapshots.get(fork_height)
        if snap is None:
            logger.warning(f"Cannot reorg: no snapshot at height {fork_height}")
            return False
        state.accounts = {k: copy.deepcopy(v) for k, v in snap.accounts.items()}
        # Clear outdated snapshots from losing branch
        for h in range(fork_height + 1, self.height + 1):
            self.snapshots.pop(h, None)
        # Capture losing blocks before removal (for rollback on error)
        lost_blocks = {h: self.blocks[h] for h in range(fork_height + 1, self.height + 1) if h in self.blocks}
        # Remove losing canonical blocks
        for h in lost_blocks:
            self.blocks.pop(h, None)
            self.snapshots.pop(h, None)
        # Replay winning branch
        try:
            for b in new_branch[fork_height + 1:]:
                self._apply_block_txs(b, state, mempool)
                # Record gravity from block content for proximity-weighted relay rewards
                state.record_gravity(self.embedder.embed(b.content))
                miner_reward = BLOCK_REWARD * (1.0 - RELAY_POOL_FRACTION)
                relay_pool = BLOCK_REWARD * RELAY_POOL_FRACTION
                state.apply_delta(b.miner_id, liquid_delta=miner_reward)
                state.distribute_relay_rewards(relay_pool, exclude_id=b.miner_id)
                self.snapshots[b.index] = copy.deepcopy(state)
                self.blocks[b.index] = b
        except ValueError as e:
            logger.warning(f"Reorg replay failed at block #{b.index}: {e}")
            state.accounts = {k: copy.deepcopy(v) for k, v in snap.accounts.items()}
            for h, orig_block in lost_blocks.items():
                self.blocks[h] = orig_block
            return False
        self.tip_hash = new_tip_hash
        self.height = new_tip.index
        self.block_pool.prune(self.height, MAX_REORG_DEPTH)
        logger.info(f"Reorg to tip {new_tip_hash[:16]} at height {self.height}")
        # Re-add orphaned TXs to mempool (validate against new canonical state)
        if mempool is not None and orphaned_tx_data:
            re_added = 0
            for tx_data in orphaned_tx_data:
                tx = Transaction.from_dict(tx_data)
                import hashlib
                th = hashlib.sha256(tx.signable()).hexdigest()
                if not mempool.has(th):
                    valid, _ = validate_tx(tx, StagingState(state))
                    if valid:
                        mempool.push(th, tx_data)
                        re_added += 1
            if re_added:
                logger.info(f"Re-added {re_added} orphaned TXs to mempool")
        return True

    def save(self, path: str):
        data = {
            "tip_hash": self.tip_hash,
            "canonical": {str(h): b.serialize() for h, b in self.blocks.items()},
            "pool": self.block_pool.serialize_pool(),
        }
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w") as f:
            json.dump(data, f, indent=2)

    def load(self, path: str):
        if not os.path.exists(path):
            return
        with open(path) as f:
            data = json.load(f)
        loaded_pool = data.get("pool", {})
        loaded_canonical = data.get("canonical", {})
        self.block_pool = BlockPool()
        self.block_pool.deserialize_pool(loaded_pool)
        self.blocks = {}
        for h_str, bd in loaded_canonical.items():
            block = Block.from_dict(bd)
            self.blocks[int(h_str)] = block
            self.block_pool.add(block)
        if not self.blocks:
            genesis = Block.genesis()
            self.blocks = {0: genesis}
            self.block_pool.add(genesis)
        max_h = max(self.blocks.keys())
        self.tip_hash = data.get("tip_hash", self.blocks[max_h].block_hash)
        self.height = max_h
        logger.info(f"Loaded chain with {len(self.blocks)} blocks, pool {len(loaded_pool)} entries")
