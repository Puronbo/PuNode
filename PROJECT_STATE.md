# Project State — Puno Calculus

> Hyperbolic consensus fabric over Poincaré ball $\mathbb{B}^{48}$ with $C_0$ as absolute anchor.

---

## Architecture

```
                    ┌───────────────────────────────┐
                    │         P2P Layer              │  TLS, Ed25519, routing, Bloom dedup
                    │  p2p/{p2p_node, protocol,      │
                    │   routing, crypto, bloom}.py   │
                    └────────┬──────────────────────┘
                             │
                    ┌────────▼────────────┐
                    │   Core Geometry      │  Hyperbolic math engine
                    │  core/{hyperbolic,   │
                    │   crease_embed,      │
                    │   engine}.py         │
                    └────────┬────────────┘
                             │
              ┌──────────────┼──────────────┐
              │              │              │
     ┌────────▼────┐ ┌──────▼──────┐ ┌─────▼──────┐
     │  Consensus  │ │  Inference  │ │   Ledger   │
     │  chain.py   │ │  aggregator │ │  state.py  │
     │  block.py   │ │  handler.py │ │  tx.py     │
     │  miner.py   │ │  protocol   │ │  mempool   │
     └─────────────┘ └─────────────┘ └────────────┘
              │              │              │
              └──────────────┼──────────────┘
                             │
                    ┌────────▼────────────┐
                    │    Fraud Handler     │  K-of-N slashing, consensus override
                    │   handlers/fraud.py  │
                    └─────────────────────┘

                    ┌─────────────────────┐
                    │  Browser / Viewport  │  CLI tool: embed → 𝔹⁴⁸ → render
                    │  browser/viewport.py  │
                    └─────────────────────┘
```

---

## Checklist

### ✅ Core Math — Hyperbolic Poincaré Ball (`core/hyperbolic.py`)
- [x] `distance(x, y)` — closed-form Poincaré distance (float64 internal, float32 I/O)
- [x] `exp_map_zero(v)` — exponential map from origin $C_0$
- [x] `log_map_zero(y)` — logarithmic map (inverse)
- [x] `mobius_add(x, y)` — Möbius gyrovector addition
- [x] `exp_map(x, v)` — exponential map at arbitrary point
- [x] `log_map(x, y)` — logarithmic map at arbitrary point
- [x] `gyro_mean(points)` — Frechet mean via Einstein midpoint iteration
- [x] `_clamp_norm(x)` — boundary guard (float64, eps=1e-6)
- [x] Self-distance returns 0.0 (even for boundary points)

### ✅ Content Embedding (`core/crease_embed.py`)
- [x] Content → SHA256 → seed → $N(0, I)$ tangent → `exp_map_zero` → $\mathbb{B}^{48}$
- [x] `rho(content)` = $1 / (1 + d(\text{embed}, C_0))$
- [x] Rho distribution: range [0.34, 0.53], mean 0.42, P90 0.46 (STD=0.10)
- [x] Deterministic: same content → same embedding across all nodes
- [x] No neural network weights, no external files

### ✅ Novelty Engine (`core/engine.py`)
- [x] `HyperbolicEngine.calculate_novelty(vector)` = $d(\text{vector}, C_0)$
- [x] Thread-pool executor for non-blocking async

### ✅ Consensus
- [x] `consensus/chain.py` — fork choice via cumulative rho, tie-break by lower hash
- [x] `consensus/miner.py` — PoW via nonce iteration, $rho \ge target\_rho$ (0.46)
- [x] `consensus/block.py` — hash-linking, Ed25519 signature, TX payload
- [x] `consensus/block_pool.py` — branch traversal, common ancestor, prune
- [x] `MAX_BLOCK_TXS = 1000`, `MAX_REORG_DEPTH = 100`, `BLOCK_REWARD = 10.0`
- [x] Mining calibrated: `target_rho=0.46` → avg 15 nonces/block, median 10

### ✅ Inference
- [x] `INFERENCE_REQUEST` → `CreaseEmbed.embed()` → `INFERENCE_RESULT`
- [x] `InferenceAggregator` — hyperbolic distance clustering + `gyro_mean`
- [x] `INFERENCE_COMMIT` — broadcast consensus vector, stored in `commit_cache`
- [x] `INFERENCE_COMMIT` handler registered in main.py
- [x] Distance threshold calibrated: 0.5 correctly separates identical-content (0.0) from non-identical (≥1.58)

### ✅ Fraud Proof
- [x] Evidence-based: `FRAUD_PROOF` carries signed `INFERENCE_RESULT` envelope
- [x] Residual recomputed independently via `HyperbolicEngine`
- [x] Consensus override: if hyperbolic distance to cached vector < 0.5, no action
- [x] K-of-N: blacklist at M=1, slash (10% stake) at M ≥ 3
- [x] Accuser ID derived from `env.pubkey`, not `sender_id`
- [x] Self-accusation rejected
- [x] Bounded blacklist with block-height TTL (100 blocks)
- [x] Corroboration dedup by `(request_id, accused_envelope, accuser_pubkey)`
- [x] Gossip relay: verified proof broadcast to all peers

### ✅ Ledger
- [x] Dual-pool accounts (liquid + stake), SHA256 keyed by node_id
- [x] TX types: TRANSFER, STAKE, UNSTAKE, SLASH
- [x] TX fee: deducted from sender, credited to address 0
- [x] Mempool with fee-based eviction (drops lowest-fee TX)
- [x] `StagingState` for speculative validation
- [x] Genesis mint 1,000,000 to address 0

### ✅ P2P Network
- [x] TLS 1.3 transport (self-signed X.509 via `cryptography`)
- [x] TLS server no longer requires client certs (`verify_mode = CERT_NONE`)
- [x] Optional plain-text mode (pass `server_tls_ctx=None, client_tls_ctx=None`)
- [x] Ed25519 signing on every `MessageEnvelope`
- [x] Persistent identity (`node_identity.json`)
- [x] GeodesicTable — landmark-based proximity routing (embed peer_id → 𝔹⁴⁸, route by hyperbolic distance)
- [x] Ping/pong handshake (inline pong in `stream_handler`) + periodic refresh (30s)
- [x] Peer eviction after 120s TTL + ping-check
- [x] PEX peer exchange (up to 8 peers, piggybacked on handshake)
- [x] Rate limiting (20 msg/s per peer), connection cap (50)
- [x] Envelope dedup by `(sender_id, seq)` + proof-hash dedup
- [x] Retry with exponential backoff (3 attempts)
- [x] Persistent routing table (`routing_table.json`, save on refresh, load on startup)
- [x] Graceful shutdown (SIGINT/SIGTERM → save state)
- [x] Message dispatch with typed handler registry
- [x] `_prune_peer_rates()` prevents memory leak in rate-limit cache
- [x] `P2PNode.__init__` accepts optional `key`, `server_tls_ctx`, `client_tls_ctx` (testability)
- [x] `_connect_args()` helper to conditionally pass TLS to `asyncio.open_connection`
- [x] `_NO_TLS` sentinel for plain-text test mode
- [x] `CoordinateBloomFilter` — content dedup via coordinate bloom (8 Kbit, 3 hashes, base64)
- [x] Bloom handshake exchange + `_update_peer_bloom()` + broadcast dedup
- [x] `broadcast()` uses `GeodesicTable.nearest(coord, k=PEX_COUNT)` for proximity-limited forwarding

### ✅ Config
- [x] All constants externalized to `config.json`
- [x] `config.py` auto-loads with `_reload_from_file()` on import
- [x] All source files import from `config` module
- [x] Stale PCA section removed (`pca.components_path`, `pca.stub_components_rows/cols`)
- [x] Stale message_queue_size, block_queue_size removed

### ✅ Validator Set — Permissioned Consensus
- [x] `config.json` — `validators.enabled` (bool) + `validators.pubkeys` (list of hex strings)
- [x] `config.py` — `VALIDATORS_ENABLED`, `VALIDATORS: set[str]` exported
- [x] `consensus/miner.py` — skips mining if node key not in validator set
- [x] `consensus/chain.py` — `_validate_block()` rejects non-validator blocks (genesis exempt)
- [x] Empty validator set = permissionless mode (fully backward compatible)

### ✅ Whitepaper + Roadmap
- [x] `WHITEPAPER.md` — mathematical foundation (Poincaré ball, $C_0$ anchor, embedding, rho, novelty, gyro_mean aggregation, fraud override, validator set)
- [x] `ROADMAP.md` — expansion roadmap (Bloom dedup → Browser → Geodesic routing → Gravity tax → Web ingestion)

### ✅ Browser / Viewport
- [x] `browser/viewport.py` — CLI tool: load node identity, CreaseEmbed query content, render norm/rho/novelty / 5-nearest-neighbor distances

### ✅ Web Ingestion Pipeline — Phase 4
- [x] `ingestion/crawler.py` — async web fetcher with semaphore concurrency, HTML-to-text extraction via stdlib `HTMLParser`
- [x] `ingestion/storage.py` — `CoordinateStore`: append-only JSONL, dedup by content SHA256, `nearest()` via linear hyperbolic-distance scan, flush/restore
- [x] `ingestion/pipeline.py` — `IngestionPipeline`: `ingest_url()` → fetch → embed → store, `ingest_text()` → embed → store, `query_neighborhood()` → nearest stored items
- [x] `browser/viewport.py` — added `ingest` (--url, --text), `neighborhood` (--query, --hash, -k), `list` subcommands
- [x] `config.json` + `config.py` — `ingestion.store_path`, `ingestion.crawler_timeout`, `ingestion.crawler_max_concurrency`, `ingestion.max_text_length`
- [x] 6 checks in `tests/test_ingestion.py` (HTML extraction, title extraction, store dedup/persist, pipeline ingest/dedup/neighborhood, crawler fetch, batch crawl)

### ✅ Gravity Tax — Phase 3 Relay Incentives
- [x] `TX_RELAY_REGISTER` / `TX_RELAY_UNREGISTER` message types (`MessageType` 15, 16)
- [x] `ledger/tx.py` — validate and apply relay TXs (min-stake check, relay bond deduction/refund)
- [x] `ledger/state.py` — `self.relays: dict[int, float]` registry, `register_relay()`, `unregister_relay()`, `distribute_relay_rewards()`
- [x] `consensus/chain.py` — block reward split: `(1 - RELAY_POOL_FRACTION)` to miner, `RELAY_POOL_FRACTION` to relay pool (equal distribution among registered relays)
- [x] `config.json` + `config.py` — `relay.min_stake` (10.0), `relay.pool_fraction` (0.1), `relay.decay` (0.99); set `pool_fraction=0` or high `min_stake` to disable
- [x] 6 relay TX checks in `tests/test_ledger.py` (register, duplicate, min-stake enforce, unregister partial, unregister full, reward distribution)

### ✅ Phase 3b — Gravity-Weighted Relay Rewards
- [x] `ledger/state.py` — `gravity_centroid` (running EMA of block content coords), `gravity_count`, `record_gravity()`, `get_relay_weight()`
- [x] `ledger/state.py` — `distribute_relay_rewards()` weights by proximity to gravity centroid (instead of equal shares)
- [x] `consensus/chain.py` — `record_gravity()` called in both `add_block()` and `reorg_to()` replay path
- [x] `state.checkpoint()` and `restore()` serialize/deserialize gravity fields (backward-compat with pre-gravity files)
- [x] Gravity decays at `RELAY_DECAY` (0.99) per block via EMA: `cₜ = 0.99·cₜ₋₁ + 0.01·block_coord`

### ✅ Phase 3c — Relay Heartbeat Gossip
- [x] `p2p/protocol.py` — `RELAY_HEARTBEAT = 17` message type
- [x] `p2p/p2p_node.py` — periodic heartbeat broadcast in `refresh_loop()` (landmark + timestamp)
- [x] `ledger/state.py` — `relay_last_seen: dict[int, float]` for liveness tracking
- [x] `main.py` — `handle_relay_heartbeat()` handler updates `state.relay_last_seen` and touches peer
- [x] `config.json` + `config.py` — `relay.heartbeat_interval_seconds` (60.0), `relay.heartbeat_timeout_seconds` (300.0)

### ✅ Phase 4c — Batch Crawl Mode
- [x] `ingestion/crawler.py` — `_LinkExtractor` HTMLParser, `_extract_links()`, `crawl_recursive(seed, max_pages, max_depth)` with same-domain filtering, depth tracking, visited-set dedup
- [x] `ingestion/pipeline.py` — `batch_crawl()` method using `_defer_flush()` for batched writing
- [x] `browser/viewport.py` — `batch-crawl` CLI subcommand (`--seed`, `--max-pages`, `--max-depth`)
- [x] `config.json` + `config.py` — `batch_crawl_max_pages` (50), `batch_crawl_max_depth` (2)
- [x] 6 ingestion checks in test suite

### VP-Tree Index
- [x] `core/vptree.py` — metric VP-tree for hyperbolic distance nearest-neighbor search
- [x] `ingestion/storage.py` — `CoordinateStore.nearest()` uses VP-tree instead of linear scan
- [x] Tree rebuilt on every store (or batch via `_defer_flush()`)
- [x] Verified exact-match against brute-force (incl. `test_batch_crawl`)

### ✅ Phase 4b — Semantic Embedding
- [x] `embedding/semantic_embed.py` — `SemanticEmbedder`: sentence-transformers model → 384-dim → random projection → 48-dim → map to 𝔹⁴⁸
- [x] `embedding/__init__.py` — package init
- [x] Backward-compatible: falls back to `CreaseEmbed` if sentence-transformers unavailable
- [x] Fixed random projection matrix (seed 42) for deterministic cross-node reproducibility
- [x] `embed()` + `rho()` interface matches `CreaseEmbed`
- [x] `config.json` — `embedding.mode` ("semantic" | "crease"), `embedding.model_name`
- [x] `config.py` — `EMBEDDING_MODE`, `EMBEDDING_MODEL_NAME` exported
- [x] `main.py` — uses `SemanticEmbedder` when `EMBEDDING_MODE == "semantic"`
- [x] `browser/viewport.py` — uses `SemanticEmbedder` when configured
- [x] `requirements.txt` — `sentence-transformers>=3.0` added

### ✅ Cleanup
- [x] Legacy `KBucket`/`RoutingTable` removed from `p2p/routing.py`
- [x] Legacy routing tests replaced with `GeodesicTable` tests (5 geodesic checks)

### ❌ Not Yet Done

**Future:**
- [ ] Benchmark novelty thresholds from real inference data (requires production traffic)

---

## Test Suite (pytest: 28 tests, standalone: ~70 checks)

| Test | File | Checks | Status |
|------|------|--------|--------|
| Unit | `tests/test_units.py` | 17 | ✅ All pass |
| P2P Integration | `tests/test_p2p_integration.py` | 4 | ✅ All pass |
| Ingestion | `tests/test_ingestion.py` | 6 | ✅ All pass |
| Ledger | `tests/test_ledger.py` | 15 | ✅ All pass |
| Reorg | `tests/test_reorg.py` | 6 | ✅ All pass |
| Fraud Proof | `tests/test_fraud_proof.py` | 21 | ✅ All pass |
| Multi-Node E2E | `tests/test_e2e_multi_node.py` | 4 | ✅ All pass |
| **Total** | | **~87** | **✅ All pass** |

---

## Current Config (`config.json`)

| Key | Value | Purpose |
|-----|-------|---------|
| `mining.target_rho` | 0.46 | Mining difficulty (P90, avg 15 nonces) |
| `mining.max_nonce` | 100,000 | PoW search cap |
| `consensus.block_reward` | 10.0 | Per-block mint |
| `consensus.max_block_txs` | 1,000 | Block tx limit |
| `consensus.max_reorg_depth` | 100 | Max reorg depth |
| `inference.quorum` | 2 | Min agreeing nodes |
| `inference.distance_threshold` | 0.5 | Hyperbolic cluster radius |
| `fraud.slash_percent` | 0.1 | 10% stake slashed |
| `fraud.distance_threshold` | 0.5 | Consensus override threshold |
| `fraud.slash_corroboration_k` | 3 | Distinct accusers for slash |
| `fraud.corroboration_window_seconds` | 3600.0 | TTL for accuser evidence |
| `mempool.max_size` | 5,000 | Mempool capacity |
| `p2p.rate_limit_per_second` | 20 | Per-peer msg rate |
| `p2p.max_concurrent_connections` | 50 | Connection cap |
| `p2p.refresh_interval_seconds` | 30.0 | Routing refresh |
| `p2p.stale_after_seconds` | 120.0 | Peer TTL before ping-check |
| `p2p.send_retries` | 3 | Send retry attempts |
| `p2p.send_connect_timeout` | 3.0 | Send connect timeout (s) |
| `p2p.send_recv_connect_timeout` | 5.0 | Send+recv connect timeout (s) |
| `p2p.send_drain_timeout` | 5.0 | Drain timeout (s) |
| `p2p.retry_backoff_seconds` | 0.5 | Exponential backoff base |
| `p2p.pex_count` | 8 | Peers exchanged in handshake |
| `p2p.max_envelope_bytes` | 65536 | Max inbound message size |
| `p2p.stream_read_timeout` | 10.0 | Inbound readline timeout |
| `p2p.peer_rate_bucket_seconds` | 0.05 | Token-bucket refill interval |
| `p2p.envelope_dedup_ttl_seconds` | 120.0 | Dedup cache TTL |
| `storage.routing_table_file` | `routing_table.json` | Persistent routing table path |
| `relay.min_stake` | 10.0 | Minimum relay bond |
| `relay.pool_fraction` | 0.1 | Fraction of block reward for relay pool |
| `relay.decay` | 0.99 | Gravity score decay per block |
| `relay.heartbeat_interval_seconds` | 60.0 | Seconds between heartbeat broadcasts |
| `relay.heartbeat_timeout_seconds` | 300.0 | Seconds before relay marked stale |
| `embedding.mode` | "semantic" | Embedder: "semantic" or "crease" |
| `embedding.model_name` | "all-MiniLM-L6-v2" | Sentence transformer model name |
| `ingestion.store_path` | `ingested.jsonl` | Content store file path |
| `ingestion.crawler_timeout` | 15.0 | HTTP fetch timeout (s) |
| `ingestion.crawler_max_concurrency` | 5 | Max concurrent HTTP fetches |
| `ingestion.max_text_length` | 50000 | Max stored text length (chars) |
| `validators.enabled` | false | Permissioned mode toggle |
| `validators.pubkeys` | [] | Authorized miner pubkeys |

---

## Key Formulas

```
embedding(content) = {
  crease:   exp_map_C0( N(0, 0.10·I) seeded_by SHA256(content) )
  semantic: sentence_transformer(content) @ R_384x48 → v/(1+‖v‖)
}
rho(content)       = 1 / (1 + distance(embedding, C0))
novelty(vector)    = distance(vector, C0)
consensus(cluster) = gyro_mean(cluster)
fraud_override    = distance(accused_output, committed_consensus) < 0.5
gravity_centroid  = EMA(block_content_coordinates, decay=0.99)
relay_weight(nid) = 1 / (1 + distance(gravity_centroid, embed(str(nid))))
```

---

## Files

```
core/hyperbolic.py          # Poincaré ball math (150 lines)
core/crease_embed.py        # Content → 𝔹^48 embedding (27 lines)
core/engine.py              # HyperbolicEngine (15 lines)
consensus/chain.py          # Fork choice, validation, reorg
consensus/miner.py          # PoW miner
consensus/block.py          # Block dataclass + hash + signature
inference/aggregator.py     # Hyperbolic clustering aggregator
handlers/fraud.py           # K-of-N fraud proof handler
ledger/state.py             # Dual-pool accounts, relay registry, reward distribution
ledger/tx.py                # Transaction dataclass + validate + apply (incl relay TXs)
p2p/p2p_node.py             # P2PNode: networking, geodesic routing, dispatch
p2p/routing.py              # GeodesicTable — hyperbolic-proximity routing (KBucket removed)
p2p/bloom.py                # CoordinateBloomFilter (8 Kbit, 3 hashes)
p2p/protocol.py             # MessageEnvelope, MessageType
p2p/crypto.py               # NodeKey, TLS contexts
config.py                   # Typed config loader (auto-import)
config.json                 # All tunable constants
tests/test_p2p_integration.py # 4-check P2P handshake/routing/messaging test
tests/test_units.py         # 17-check unit test suite
tests/test_reorg.py         # 8-check reorg + state recovery test
tests/test_ledger.py        # 15-check ledger + slashing + relay TX test
tests/test_fraud_proof.py   # 21-check end-to-end fraud test
tests/test_ingestion.py     # 6-check ingestion pipeline test (store, crawler, pipeline, batch crawl)
tests/bench_mining.py       # Mining difficulty benchmark
tests/bench_distances.py    # Distance threshold calibration
ingestion/pipeline.py       # Ingest pipeline: fetch → embed → store → query
ingestion/crawler.py        # Async web fetcher + HTML-to-text extraction
ingestion/storage.py        # JSONL coordinate store + nearest-neighbor scan
browser/viewport.py         # CLI viewport — embed + render + ingest + neighborhood
embedding/semantic_embed.py # SemanticEmbedder: sentence-transformers → 𝔹⁴⁸ (optional)
embedding/__init__.py       # Embedding package init
HYPERBOLIC_PLAN.md          # Phase-by-phase implementation log
WHITEPAPER.md               # $C_0$ geometry whitepaper
PROJECT_STATE.md            # This file
```
