from typing import Optional

import numpy as np
from core.hyperbolic import distance


class GeodesicTable:
    """Hyperbolic-proximity routing table.

    Each peer is stored with a *landmark coordinate* — the deterministic
    embedding of its node_id into B^48.  Routing to a target coordinate p
    selects the peers whose landmarks are hyperbolically closest to p.
    """

    def __init__(self, node_id: int, landmark: list, max_peers: int = 160):
        self.node_id = node_id
        self.landmark = np.asarray(landmark, dtype=np.float32)  # this node's position
        self.max_peers = max_peers
        # peer_id -> (landmark_coord, address)
        self._peers: dict[int, tuple] = {}

    def add_peer(self, peer_id: int, address, landmark: Optional[list] = None) -> bool:
        if peer_id in self._peers:
            return True
        if len(self._peers) >= self.max_peers:
            return False
        if landmark is None:
            landmark = [0.0] * 48  # unknown — place at origin
        self._peers[peer_id] = (np.asarray(landmark, dtype=np.float32), address)
        return True

    def evict(self, peer_id: int):
        self._peers.pop(peer_id, None)

    def all_peers(self):
        return [(pid, addr, lm.tolist()) for pid, (lm, addr) in self._peers.items()]

    def has_peer(self, peer_id: int) -> bool:
        return peer_id in self._peers

    def nearest(self, target: list, k: int = 8) -> list:
        """Return up to k peers whose landmark is closest to target (by hyperbolic distance)."""
        t = np.asarray(target, dtype=np.float32)
        scored = []
        for pid, (lm, addr) in self._peers.items():
            d = float(distance(lm, t))
            scored.append((d, pid, addr))
        scored.sort(key=lambda x: x[0])
        return [(pid, addr) for _, pid, addr in scored[:k]]

    def serialize(self) -> list:
        return [
            (pid, list(addr), lm.tolist())
            for pid, (lm, addr) in self._peers.items()
        ]

    def deserialize(self, data: list):
        for entry in data:
            if len(entry) == 3:
                pid, addr, lm = entry
                self._peers[pid] = (np.asarray(lm, dtype=np.float32), tuple(addr))
            elif len(entry) == 2:
                pid, addr = entry
                self._peers[pid] = (np.zeros(48, dtype=np.float32), tuple(addr))
