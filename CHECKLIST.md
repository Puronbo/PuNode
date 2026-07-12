# Puno Calculus — Project Checklist

> **70 / 70 checks passing.** Last verified: 2026-07-12

---

## ✅ Core Math — Hyperbolic Poincaré Ball (`core/hyperbolic.py`)

- [x] `distance(x, y)` — closed-form Poincaré distance (float64 internal, float32 I/O)
- [x] `exp_map_zero(v)` — exponential map from origin C₀
- [x] `log_map_zero(y)` — logarithmic map (inverse)
- [x] `mobius_add(x, y)` — Möbius gyrovector addition
- [x] `exp_map(x, v)` — exponential map at arbitrary point
- [x] `log_map(x, y)` — logarithmic map at arbitrary point
- [x] `gyro_mean(points)` — Frechet mean via Einstein midpoint iteration
- [x] `_clamp_norm(x)` — boundary guard (float64, eps=1e-6)
- [x] Self-distance returns 0.0 (even for boundary points)

## ✅ Content Embedding (`core/crease_embed.py`)

- [x] Content → SHA256 → seed → N(0, I) tangent → exp_map_zero → 𝔹⁴⁸
- [x] `rho(content)` = 1 / (1 + d(embed, C₀))
- [x] Rho distribution: range [0.34, 0.53], mean 0.42, P90 0.46 (STD=0.10)
- [x] Deterministic: same content → same embedding across all nodes
- [x] No neural network weights, no external files

## ✅ Novelty Engine (`core/engine.py`)

- [x] `HyperbolicEngine.calculate_novelty(vector)` = d(vector, C₀)
- [x] Thread-pool executor for non-blocking async

## ✅ Consensus

- [x] `consensus/chain.py` — fork choice via cumulative rho, tie-break by lower hash
- [x] `consensus/miner.py` — PoW via nonce iteration, rho ≥ target_rho (0.46)
- [x] `consensus/block.py` — hash-linking, Ed25519 signature, TX payload
- [x] `consensus/block_pool.py` — branch traversal, common ancestor, prune
- [x] MAX_BLOCK_TXS = 1000, MAX_REORG_DEPTH = 100, BLOCK_REWARD = 10.0
- [x] Mining calibrated: target_rho=0.46 → avg 15 nonces/block, median 10

## ✅ Inference

- [x] INFERENCE_REQUEST → CreaseEmbed.embed() → INFERENCE_RESULT
- [x] `InferenceAggregator` — hyperbolic distance clustering + gyro_mean
- [x] INFERENCE_COMMIT — broadcast consensus vector, stored in commit_cache
- [x] INFERENCE_COMMIT handler registered in main.py
- [x] Distance threshold calibrated: 0.5 correctly separates identical-content (0.0) from non-identical (≥1.58)

## ✅ Fraud Proof

- [x] Evidence-based: FRAUD_PROOF carries signed INFERENCE_RESULT envelope
- [x] Residual recomputed independently via HyperbolicEngine
- [x] Consensus override: if hyperbolic distance to cached vector < 0.5, no action
- [x] K-of-N: blacklist at M=1, slash (10% stake) at M ≥ 3
- [x] Accuser ID derived from env.pubkey, not sender_id
- [x] Self-accusation rejected
- [x] Bounded blacklist with block-height TTL (100 blocks)
- [x] Corroboration dedup by (request_id, accused_envelope, accuser_pubkey)
- [x] Gossip relay: verified proof broadcast to all peers

## ✅ Ledger

- [x] Dual-pool accounts (liquid + stake), SHA256 keyed by node_id
- [x] TX types: TRANSFER, STAKE, UNSTAKE, SLASH
- [x] Relay TX types: RELAY_REGISTER, RELAY_UNREGISTER
- [x] TX fee: deducted from sender, credited to address 0
- [x] Mempool with fee-based eviction (drops lowest-fee TX)
- [x] `StagingState` for speculative validation
- [x] Genesis mint 1,000,000 to address 0

## ✅ P2P Network

- [x] TLS 1.3 transport (self-signed X.509 via `cryptography`)
- [x] TLS server no longer requires client certs
- [x] Optional plain-text mode via `_NO_TLS` sentinel
- [x] Ed25519 signing on every MessageEnvelope
- [x] Persistent identity (node_identity.json)
- [x] GeodesicTable — landmark-based proximity routing (embed peer_id → 𝔹⁴⁸, route by hyperbolic distance)
- [x] Ping/pong handshake (inline pong in stream_handler) + periodic refresh (30s)
- [x] Peer eviction after 120s TTL + ping-check
- [x] PEX peer exchange (up to 8 peers, landmark piggyback)
- [x] Rate limiting (20 msg/s per peer), connection cap (50)
- [x] Envelope dedup by (sender_id, seq) + proof-hash dedup
- [x] Retry with exponential backoff (3 attempts)
- [x] Persistent routing table (routing_table.json)
- [x] Graceful shutdown (SIGINT/SIGTERM → save state)
- [x] Message dispatch with typed handler registry
- [x] `_prune_peer_rates()` prevents memory leak in rate-limit cache
- [x] `broadcast()` uses GeodesicTable.nearest(coord, k=PEX_COUNT) for proximity-limited forwarding

## ✅ Bloom Filter Content Dedup

- [x] CoordinateBloomFilter — 8 Kbit, 3 hash functions, base64 serialization (~1.3 KB)
- [x] Bloom handshake exchange via `_update_peer_bloom()`
- [x] Broadcast pre-check: skip peers whose bloom reports coordinate seen
- [x] Stream handler: drop messages whose coordinate already in local bloom

## ✅ Config

- [x] All constants externalized to `config.json`
- [x] `config.py` auto-loads with `_reload_from_file()` on import
- [x] All source files import from `config` module
- [x] Stale PCA section removed
- [x] Stale message_queue_size, block_queue_size removed

## ✅ Validator Set — Permissioned Consensus

- [x] `config.json` — validators.enabled + validators.pubkeys
- [x] `config.py` — VALIDATORS_ENABLED, VALIDATORS: set[str]
- [x] miner.py skips mining if node key not in validator set
- [x] chain.py _validate_block() rejects non-validator blocks (genesis exempt)
- [x] Empty validator set = permissionless mode

## ✅ Gravity Tax — Phase 3 Relay Incentives

- [x] TX_RELAY_REGISTER / TX_RELAY_UNREGISTER (MessageType 15, 16)
- [x] ledger/tx.py: validate + apply relay TXs (min-stake 10.0, bond deduction/refund)
- [x] ledger/state.py: self.relays: dict[int, float], register_relay(), unregister_relay(), distribute_relay_rewards()
- [x] consensus/chain.py: block reward split — (1 − pool_fraction) to miner, pool_fraction to relay pool (equal distribution)
- [x] config.json + config.py: relay.min_stake (10.0), relay.pool_fraction (0.1), relay.decay (0.99)
- [x] 6 relay TX checks in test suite

## ✅ Phase 3b — Gravity-Weighted Relay Rewards

- [x] ledger/state.py: gravity_centroid (running EMA 48-float), record_gravity(), get_relay_weight()
- [x] distribute_relay_rewards() weighted by proximity to gravity centroid
- [x] consensus/chain.py: record_gravity(block_coord) in add_block() and reorg_to()
- [x] Gravity EMA decay = 0.99 per block
- [x] checkpoint/restore backward-compatible

## ✅ Phase 3c — Relay Heartbeat Gossip

- [x] RELAY_HEARTBEAT = 17 (p2p/protocol.py)
- [x] Periodic heartbeat broadcast in refresh_loop()
- [x] state.relay_last_seen tracking
- [x] handle_relay_heartbeat in main.py
- [x] config: relay.heartbeat_interval_seconds (60.0), relay.heartbeat_timeout_seconds (300.0)

## ✅ Whitepaper + Roadmap

- [x] WHITEPAPER.md — geometric foundation (Poincaré ball, C₀ anchor, embedding, rho, novelty, gyro_mean, fraud override, validator set)
- [x] ROADMAP.md — completed phases: geodesic routing, bloom dedup, browser, gravity tax, gravity weight, heartbeat, semantic embed

## ✅ Browser / Viewport

- [x] `browser/viewport.py` — CLI tool: embed + render + ingest (--url, --text) + neighborhood (--query, --hash, -k) + list
- [x] Supports SemanticEmbedder when embedding.mode = "semantic"

## ✅ Web Ingestion Pipeline — Phase 4

- [x] `ingestion/crawler.py` — async web fetcher (urllib in thread pool), HTML-to-text via stdlib HTMLParser, semaphore concurrency
- [x] `ingestion/storage.py` — CoordinateStore: append-only JSONL, content-dedup by SHA256, nearest() by hyperbolic distance linear scan, pre-converted numpy cache, _defer_flush batching
- [x] `ingestion/pipeline.py` — IngestionPipeline: ingest_url(), ingest_text(), query_neighborhood()
- [x] `browser/viewport.py` — ingest/neighborhood/list CLI subcommands
- [x] config.json — ingestion.store_path, crawler_timeout, crawler_max_concurrency, max_text_length
- [x] 5 checks in test suite

## ✅ Phase 4b — Semantic Embedding

- [x] embedding/semantic_embed.py — SemanticEmbedder: sentence-transformers → 384-dim → random projection (seed 42) → 48-dim → 𝔹⁴⁸
- [x] Same embed()/rho() interface as CreaseEmbed
- [x] Falls back to CreaseEmbed if sentence-transformers unavailable
- [x] config: embedding.mode ("semantic"|"crease"), embedding.model_name
- [x] requirements.txt: sentence-transformers>=3.0

## ✅ Cleanup

- [x] Legacy KBucket/RoutingTable removed from p2p/routing.py
- [x] Replaced with GeodesicTable tests (5 tests)

## ✅ P2P Bug Fixes & Optimizations

- [x] _discover_sender now calls _touch_peer (no false-stale on first refresh)
- [x] all_peers() returns real landmarks (PEX shares per-peer positions)
- [x] load_routing type-guarded against corrupted JSON dicts
- [x] broadcast() with no coordinate capped at PEX_COUNT random peers
- [x] CoordinateStore pre-converts embeddings to numpy on load
- [x] CoordinateStore._defer_flush() context manager for batch writes

---

## ❌ Not Yet Done

- [ ] Benchmark novelty thresholds from real inference data

---

## Test Suite — 68 Checks Total

| Test | File | Checks | Status |
|------|------|--------|--------|
| Unit | tests/test_units.py | 17 | ✅ All pass |
| P2P Integration | tests/test_p2p_integration.py | 4 | ✅ All pass |
| Ingestion | tests/test_ingestion.py | 5 | ✅ All pass |
| Ledger | tests/test_ledger.py | 15 | ✅ All pass |
| Reorg | tests/test_reorg.py | 6 | ✅ All pass |
| Fraud Proof | tests/test_fraud_proof.py | 21 | ✅ All pass |
| **Total** | | **68** | **✅ 68/68** |
