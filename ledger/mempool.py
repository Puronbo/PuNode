from collections import OrderedDict

from config import MEMPOOL_MAX_SIZE
from .tx import Transaction


class Mempool:
    def __init__(self, maxsize: int = MEMPOOL_MAX_SIZE):
        self._map: OrderedDict[str, dict] = OrderedDict()  # tx_hash -> tx_data
        self._maxsize = maxsize

    def push(self, tx_hash: str, tx_data: dict):
        self._map[tx_hash] = tx_data
        if len(self._map) > self._maxsize:
            self._evict_lowest_fee()

    def remove(self, tx_hash: str):
        self._map.pop(tx_hash, None)

    def has(self, tx_hash: str) -> bool:
        return tx_hash in self._map

    def all(self) -> list:
        return list(self._map.values())

    def count(self) -> int:
        return len(self._map)

    def _evict_lowest_fee(self):
        if not self._map:
            return
        lowest = min(self._map.keys(),
                     key=lambda h: Transaction.from_dict(self._map[h]).fee)
        del self._map[lowest]
