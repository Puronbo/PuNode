# Hyperbolic Pivot — Implementation Plan

**Date**: 2026-07-11
**Status**: Planning complete, not yet implemented

## Vision

Replace Euclidean PCA + random-projection embedding with **Poincaré ball hyperbolic geometry**. The origin $C_0$ becomes the absolute anchor: mining difficulty, inference novelty, consensus clustering, and fraud detection all derive from hyperbolic distance to $C_0$.

This isn't just a math swap — it makes the system's geometry reflect the semantic hierarchy of the knowledge it processes, with $C_0$ as the verifiable ground truth.

---

## Phase 0 — Math Library (`core/hyperbolic.py`) [NEW FILE]

Pure-numpy implementation of Poincaré ball $\mathbb{B}^d$ ($d=48$).

```
distance(x, y)    = arcosh(1 + 2·‖x−y‖² / ((1−‖x‖²)(1−‖y‖²)))
exp_map(x, v)     — map tangent vector v at point x into the ball
log_map(x, y)     — inverse: direction from x to y
gyro_mean(points) — Frechet mean via Einstein midpoint iteration (max 10 iters)
```

Interface: all float32, no external deps beyond numpy.

---

## Phase 1 — Rewrite `core/crease_embed.py`

| Before | After |
|--------|-------|
| SHA256 seed → NN forward pass → ℝ^48 | SHA256 seed → tangent sample → exp_map at $C_0$ → point in $\mathbb{B}^{48}$ |
| `rho` = fraction of ReLUs near zero | `rho` = $1 / (1 + \text{distance}(\text{embed}, C_0))$ |
| ~70 lines, NN weights | ~20 lines, no weights |

`CreaseEmbed.__init__()` loses all NN parameters. The class becomes a pure function of the content hash.

`rho` range: $(0, 1]$. Points exactly at $C_0$ give $\rho=1$ (impossible for real content). Random content clusters near the boundary ($\rho \approx 0.02$–$0.15$ depending on tangent variance). This creates a natural PoW difficulty curve.

---

## Phase 2 — Rewrite `core/engine.py`

**PCAEngine → HyperbolicEngine** (~40 lines).

```python
class HyperbolicEngine:
    async def calculate_novelty(self, vector) -> float:
        return hyperbolic.distance(vector, [0.0] * 48)
```

`novelty = distance from C_0`. Normal outputs cluster near origin (low distance = low novelty). Anomalous/bogus outputs fall farther out. Threshold calibration: sample honest outputs, set threshold at P95 of observed distances.

Delete `fit_pca.py` — no longer needed.

---

## Phase 3 — Consensus (`consensus/miner.py`, `consensus/chain.py`)

**Minimal changes**. `rho` is still a float, fork-choice still sums cumulative rho, `_validate_block` still checks `abs(rho - block.rho) > RHO_TOLERANCE`. Only the *derivation* of rho changes (handled by embedder).

**Risk**: mining difficulty curve changes. Mitigation: sample 10K random contents, compute their rho values, set `TARGET_RHO` at P90. This is a one-line config change. `MAX_NONCE` catch prevents infinite loops during calibration.

---

## Phase 4 — Inference Aggregator (`inference/aggregator.py`)

| Before | After |
|--------|-------|
| Cosine-similarity clustering | Hyperbolic distance clustering |
| Euclidean mean of cluster | Gyrovector Frechet mean (`gyro_mean`) |
| Threshold: `sim_matrix >= 0.95` | Threshold: `dist_matrix < 0.5` (tunable) |

The `_try_consensus` method:
1. Build distance matrix instead of similarity matrix
2. Find cluster by `dist < threshold` instead of `sim >= threshold`
3. Compute consensus via `gyro_mean()` instead of `np.mean()`
4. Serialization (`consensus_vector: list`) unchanged

**Risk**: `gyro_mean` may diverge for very spread clusters. Mitigation: 10-iteration cap, fallback to Euclidean mean (which still lives in $\mathbb{B}^d$ for tight clusters).

---

## Phase 5 — Fraud Proof (`handlers/fraud.py`)

| Before | After |
|--------|-------|
| `_cosine_similarity(a, b)` — Euclidean dot product | `hyperbolic.distance(a, b)` |
| Threshold: `COSINE_SIMILARITY_THRESHOLD = 0.95` | `FRAUD_DISTANCE_THRESHOLD = 0.5` |
| Residual: Euclidean PCA residual | Residual: `engine.calculate_novelty` = hyperbolic distance from $C_0$ |

Logic identical. The cosine check at line 117 becomes a distance check: if `distance(output, consensus) < threshold`, override the fraud accusation.

---

## Phase 6 — Config & Cleanup

- `config.json`: add `inference.hyperbolic_threshold: 0.5`, `fraud.distance_threshold: 0.5`. Remove `pca.*` or keep for backward compat.
- `main.py`: import `HyperbolicEngine` instead of `PCAEngine`
- Delete `fit_pca.py`
- Remove `torch` from requirements.txt (already done)
- Remove `fitz` from requirements.txt (already done)

---

## Files with Zero Changes

| Category | Files |
|----------|-------|
| P2P layer | `p2p/p2p_node.py`, `p2p/protocol.py`, `p2p/routing.py`, `p2p/crypto.py` |
| Ledger | `ledger/state.py`, `ledger/tx.py`, `ledger/mempool.py` |
| Block | `consensus/block.py`, `consensus/block_pool.py` |
| Handlers | `handlers/fraud.py` (math change only), all other handlers |
| Protocol | `inference/protocol.py` |
| Config | `config.py`, `config.json` (additive only) |

---

## Risk Register

| Risk | Likelihood | Mitigation |
|------|-----------|------------|
| Mining difficulty curve shifts unpredictably | Medium | Calibrate `TARGET_RHO` empirically before deploy; `MAX_NONCE` catches infinite loops |
| `gyro_mean` doesn't converge for edge-case clusters | Low | 10-iter limit + Euclidean fallback |
| Fraud FP rate changes with new threshold | Medium | Run existing `test_fraud_proof.py` with hyperbolic math; tune threshold to match current FP rate |
| Saved chain/state from Euclidean world invalid | Certain | Re-genesis or migration flag for hyperbolic chain |
| `rho` distribution too flat (poor PoW granularity) | Low | Adjust tangent variance or use `rho = 1 / (1 + d²)` for sharper curve |

---

## Feasibility Assessment

All operations are standard hyperbolic geometry (Poincaré ball model), used in production systems for representation learning since Nickel & Kiela 2017. No research required — only implementation:

- **Exp/log maps**: closed-form equations, ~5 lines each
- **Distance**: closed-form, ~3 lines
- **Gyrovector mean**: iterative but guaranteed convergence for bounded clusters (Ungar 2008)
- **Mining curve**: empirically calibratable, no proof needed

**Total new code**: ~200 lines across `core/hyperbolic.py`, `core/crease_embed.py`, `core/engine.py`
**Total changed code**: ~60 lines across `inference/aggregator.py`, `handlers/fraud.py`, `main.py`, `config.json`
**Deleted**: `fit_pca.py`

**Timeline estimate**: 1–2 months including testing and calibration.

---

## Session Log

### 2026-07-11
- Full hyperbolic pivot plan documented
- Core math library (Phase 0) not yet implemented
- NN-based `CreaseEmbed` still in place
- Euclidean PCAEngine still active
- All 4 test suites currently passing (Euclidean baseline)

### 2026-07-11 (later)
- **Phase 0 complete**: `core/hyperbolic.py` written and tested
  - `distance`, `exp_map_zero`, `log_map_zero` — round-trip verified (error < 1e-5)
  - `mobius_add`, `exp_map`, `log_map` — general maps verified
  - `gyro_mean` — Frechet mean converges on tight clusters
  - Embedding scale calibrated: tangent `std=0.10` gives avg ball norm ~0.59, p99 ~0.69 (safe from boundary)
  - Boundary precision loss at norm > 0.95: fixed by using float64 internally in `_clamp_norm` and `distance`

### 2026-07-11 (final — all phases complete)
- **Phase 1 complete**: `core/crease_embed.py` rewritten — NN fully removed
  - `embed()`: hash→seed→tangent→`exp_map_zero()`→point in 𝔹^48
  - `rho()`: `1/(1+distance(embed, C₀))`
  - Distribution: rho ∈ [0.34, 0.53] for STD=0.10, mean=0.42, P90=0.46

- **Phase 2 complete**: `core/engine.py` → `HyperbolicEngine`
  - `calculate_novelty(vector)` = `distance(origin, vector)`

- **Phase 3 complete**: `TARGET_RHO` recalibrated to 0.46 (P90 of hyperbolic rho dist)
  - `test_reorg.py` updated with new target_rho values (0.34 canon, 0.475 fork)
  - All reorg tests pass deterministically (3 fork blocks > 2 canon blocks)

- **Phase 4 complete**: `inference/aggregator.py` — hyperbolic clustering + `gyro_mean`
  - Distance matrix instead of cosine similarity matrix
  - Gyrovector Frechet mean instead of Euclidean mean
  - Threshold: `dist_matrix < 0.5` (config key `distance_threshold`)

- **Phase 5 complete**: `handlers/fraud.py` — hyperbolic distance
  - `_cosine_similarity` removed, replaced with `hyperbolic.distance`
  - Consensus override threshold: `distance < 0.5`
  - Config: `fraud.distance_threshold: 0.5`

- **Phase 6 complete**: PCA artifacts deleted (`fit_pca.py`, `components.npy`, `calibration.npz`)

**Discovery**: Points outside the Poincaré ball (norm ≥ 1) cause `distance()` to return `inf`. This happens when Euclidean noise is added to hyperbolic embeddings. Fix: always use `exp_map_zero()` with a large tangent to generate far-out points that stay inside the ball. All test fraud outputs now use `exp_map_zero(v * 5.0)` instead of Euclidean `v + noise*5.0`.

**All 4 test suites pass**: reorg (8 checks), ledger (9 checks), fraud proof (21 checks), units (17 checks).
