import hashlib


def xor_distance_bit_length(a: int, b: int) -> int:
    dist = a ^ b
    return dist.bit_length() - 1 if dist > 0 else 0
