"""Coordinate Bloom filter — deduplicates content by embedding coordinate.

Small enough for handshake payloads (~1.3 KB serialized).
False positive rate ~5% for 100 items at 8192 bits / 3 hashes.
"""

import base64
import hashlib
import struct
from array import array
from typing import Optional


def _hash_coord(coords: list, seed: int) -> int:
    h = hashlib.sha256()
    h.update(struct.pack("<i", seed))
    for v in coords:
        h.update(struct.pack("<f", v))
    return int.from_bytes(h.digest()[:8], "big")


class CoordinateBloomFilter:
    def __init__(self, bits: int = 8192, num_hashes: int = 3):
        if bits < 1:
            raise ValueError("bits must be >= 1")
        self.bits = bits
        self.num_hashes = num_hashes
        self._bitarray = array("B", [0]) * ((bits + 7) // 8)

    def _set_bit(self, pos: int):
        byte_idx = pos >> 3
        bit_mask = 1 << (pos & 7)
        self._bitarray[byte_idx] |= bit_mask

    def _test_bit(self, pos: int) -> bool:
        byte_idx = pos >> 3
        bit_mask = 1 << (pos & 7)
        return bool(self._bitarray[byte_idx] & bit_mask)

    def add(self, coordinates: list):
        for i in range(self.num_hashes):
            h = _hash_coord(coordinates, i) % self.bits
            self._set_bit(h)

    def check(self, coordinates: list) -> bool:
        for i in range(self.num_hashes):
            h = _hash_coord(coordinates, i) % self.bits
            if not self._test_bit(h):
                return False
        return True

    def union(self, other: "CoordinateBloomFilter") -> "CoordinateBloomFilter":
        if self.bits != other.bits:
            raise ValueError("Cannot union filters of different sizes")
        result = CoordinateBloomFilter(self.bits, self.num_hashes)
        for i in range(len(self._bitarray)):
            result._bitarray[i] = self._bitarray[i] | other._bitarray[i]
        return result

    def serialize(self) -> dict:
        return {
            "b": self.bits,
            "h": self.num_hashes,
            "d": base64.b64encode(self._bitarray.tobytes()).decode(),
        }

    @classmethod
    def deserialize(cls, data: dict) -> "CoordinateBloomFilter":
        bf = cls(bits=data.get("b", data.get("bits", 8192)),
                 num_hashes=data.get("h", data.get("num_hashes", 3)))
        raw_hex = data.get("d", data.get("data", ""))
        try:
            raw = base64.b64decode(raw_hex)
        except Exception:
            raw = bytes.fromhex(raw_hex)
        bf._bitarray = array("B", raw)
        return bf
