import json
import os
import numpy as np

from .account import Account
from config import RELAY_DECAY

STATE_FILE = "ledger_state.json"


class State:
    def __init__(self):
        self.accounts: dict[int, Account] = {}
        self.relays: dict[int, float] = {}  # node_id -> relay bond
        self.gravity_centroid: list[float] = [0.0] * 48
        self.gravity_count: int = 0
        self.relay_last_seen: dict[int, float] = {}

    def get_or_create(self, address: int) -> Account:
        if address not in self.accounts:
            self.accounts[address] = Account(address=address)
        return self.accounts[address]

    def get(self, address: int) -> Account | None:
        return self.accounts.get(address)

    def apply_delta(self, address: int, liquid_delta: float = 0.0, stake_delta: float = 0.0, nonce_delta: int = 0):
        acc = self.get_or_create(address)
        acc.liquid += liquid_delta
        acc.stake += stake_delta
        acc.nonce += nonce_delta
        if acc.liquid < -1e-9 or acc.stake < -1e-9:
            raise ValueError(f"Insufficient balance for {address}: liquid={acc.liquid}, stake={acc.stake}")

    def checkpoint(self):
        data = {
            "accounts": {str(k): v.serialize() for k, v in self.accounts.items()},
            "relays": {str(k): v for k, v in self.relays.items()},
            "gravity_centroid": self.gravity_centroid,
            "gravity_count": self.gravity_count,
        }
        with open(STATE_FILE, "w") as f:
            json.dump(data, f, indent=2)

    def register_relay(self, node_id: int, amount: float):
        self.relays[node_id] = self.relays.get(node_id, 0.0) + amount

    def unregister_relay(self, node_id: int, amount: float):
        cur = self.relays.get(node_id, 0.0)
        if amount >= cur:
            self.relays.pop(node_id, None)
        else:
            self.relays[node_id] = cur - amount

    def record_gravity(self, coordinate: list[float]):
        decay = RELAY_DECAY
        if self.gravity_count == 0:
            self.gravity_centroid = list(coordinate)
        else:
            for i in range(48):
                self.gravity_centroid[i] = decay * self.gravity_centroid[i] + (1.0 - decay) * coordinate[i]
        self.gravity_count += 1

    def get_relay_weight(self, relay_node_id: int) -> float:
        if self.gravity_count == 0:
            return 1.0
        from core.crease_embed import CreaseEmbed
        lm = CreaseEmbed().embed(str(relay_node_id))
        from core.hyperbolic import distance
        d = float(distance(self.gravity_centroid, lm))
        return 1.0 / (1.0 + d)

    def distribute_relay_rewards(self, pool: float, exclude_id: int = 0):
        """Distribute relay pool weighted by proximity to gravity centroid."""
        eligible = [nid for nid, bond in self.relays.items() if bond > 0 and nid != exclude_id]
        if not eligible:
            return
        if self.gravity_count == 0:
            share = pool / len(eligible)
            for nid in eligible:
                self.apply_delta(nid, liquid_delta=share)
            return
        weights = [self.get_relay_weight(nid) for nid in eligible]
        total_w = sum(weights)
        for nid, w in zip(eligible, weights):
            self.apply_delta(nid, liquid_delta=pool * w / total_w)

    def copy(self) -> "State":
        s = State()
        s.accounts = {k: Account(v.address, v.nonce, v.liquid, v.stake) for k, v in self.accounts.items()}
        s.relays = dict(self.relays)
        s.gravity_centroid = list(self.gravity_centroid)
        s.gravity_count = self.gravity_count
        s.relay_last_seen = dict(self.relay_last_seen)
        return s

    def restore(self):
        if os.path.exists(STATE_FILE):
            with open(STATE_FILE) as f:
                data = json.load(f)
            if "accounts" in data:
                self.accounts = {int(k): Account.from_dict(v) for k, v in data["accounts"].items()}
                self.relays = {int(k): v for k, v in data.get("relays", {}).items()}
                self.gravity_centroid = data.get("gravity_centroid", [0.0] * 48)
                self.gravity_count = data.get("gravity_count", 0)
            else:
                self.accounts = {int(k): Account.from_dict(v) for k, v in data.items()}


class StagingState:
    """Speculative state overlay for mempool validation.

    Wraps a committed State and applies deltas in-memory without modifying
    the base. Allows sequential validation of pending TXs (nonce ordering,
    balance checks) against a consistent snapshot of the committed ledger
    plus already-validated-but-uncommitted TXs.
    """

    def __init__(self, base: State):
        self._base = base
        self._deltas: dict[int, dict[str, float]] = {}  # address -> {"liquid": float, "stake": float, "nonce": float}

    def get(self, address: int):
        base_acc = self._base.get(address)
        if base_acc is None:
            return None
        d = self._deltas.get(address, {})
        from .account import Account
        return Account(
            address=address,
            nonce=int(base_acc.nonce + d.get("nonce", 0)),
            liquid=base_acc.liquid + d.get("liquid", 0.0),
            stake=base_acc.stake + d.get("stake", 0.0),
        )

    def apply_delta(self, address: int, liquid_delta: float = 0.0, stake_delta: float = 0.0, nonce_delta: int = 0):
        if address not in self._deltas:
            self._deltas[address] = {"liquid": 0.0, "stake": 0.0, "nonce": 0.0}
        base_acc = self._base.get(address)
        if base_acc is None:
            from .account import Account
            base_acc = Account(address=address)
        d = self._deltas[address]
        new_liquid = base_acc.liquid + d["liquid"] + liquid_delta
        new_stake = base_acc.stake + d["stake"] + stake_delta
        if new_liquid < -1e-9 or new_stake < -1e-9:
            raise ValueError(f"Insufficient balance for {address}")
        d["liquid"] += liquid_delta
        d["stake"] += stake_delta
        d["nonce"] += nonce_delta

    def commit(self):
        """Apply all staged deltas to the base state."""
        for address, d in self._deltas.items():
            self._base.apply_delta(
                address,
                liquid_delta=d["liquid"],
                stake_delta=d["stake"],
                nonce_delta=int(d["nonce"]),
            )
