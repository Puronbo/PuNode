# Roadmap — Deterministic Hyperbolic Manifold Fabric

## Current Foundation (Shipped)

```
core/hyperbolic.py       # Poincaré ball math (distance, exp_map, gyro_mean)
core/crease_embed.py     # Content → 𝔹^48 deterministic embedding
core/engine.py           # HyperbolicEngine (novelty = distance from C0)
consensus/               # PoW mining, fork choice, reorg, block validation
inference/               # Request → result → hyperbolic clustering → commitment
handlers/fraud.py        # K-of-N slashing, distance-based consensus override
p2p/                     # GeodesicTable routing, Bloom dedup, Ed25519, TLS
ledger/                  # Dual-pool accounts, relay registry, StagingState
tests/                   # 65 checks, all passing
config.json/.py          # All constants externalized
WHITEPAPER.md            # Geometry whitepaper
browser/viewport.py      # CLI viewport — embed query → render 𝔹⁴⁸ neighborhood
```

---

## Phase 1 — Geodesic Gossip Engine

**Replace Kademlia XOR routing with hyperbolic-proximity-based gossip.**

### Concept
- Nodes are identified by their *content neighborhood* rather than random node IDs.
- Instead of `RoutingTable` indexed by XOR distance between node IDs, nodes maintain a Voronoi-like partition of $\mathbb{B}^{48}$.
- Gossip is directed: a message with embedding coordinate $p$ is forwarded to the node(s) whose "zone" contains $p$.
- Dedup is trivial: same embedding coordinate → same hash → Bloom filter says "seen, skip."

### Files affected
- `p2p/routing.py` — Replace 160-bucket Kademlia with zone-based routing table
- `p2p/p2p_node.py` — Replace broadcast with geodesic multicast
- `p2p/protocol.py` — May need new message types for zone advertisement
- `tests/test_p2p_integration.py` — Rewrite for geodesic routing

### Dependencies
- Hyperbolic distance between any two points (already exists)
- Ability to partition $\mathbb{B}^{48}$ into zones (new — Voronoi diagram in hyperbolic space or random landmark flooding)

---

## Phase 2 — Browser / Viewport Layer

**AI agent that translates natural language → coordinate → renders neighborhood.**

### Concept
- A CLI or local web UI that accepts natural language queries.
- The query is embedded via `CreaseEmbed.embed()` → coordinate $p \in \mathbb{B}^{48}$.
- The agent queries the P2P network for data near $p$ (via geodesic gossip from Phase 1).
- Results are summarized by an LLM or template-based aggregator.

### New files
- `browser/agent.py` — Intent parser, coordinate resolution, neighborhood query
- `browser/viewport.py` — Result rendering (terminal or HTML)
- `browser/helpdesk.py` — AI prompt templates for cluster summarization

---

## Phase 3 — Relay Incentives ("Gravity Tax") ✅ Shipped

**Stake-based relay rewards built into block reward split.**

### Shipped (Phase 3a — equal distribution)
- [x] `TX_RELAY_REGISTER` / `TX_RELAY_UNREGISTER` (MessageType 15, 16)
- [x] `ledger/state.py`: relay registry (`self.relays: dict[int, float]`), `register_relay()`, `unregister_relay()`, `distribute_relay_rewards()`
- [x] `ledger/tx.py`: validate & apply relay TXs (min-stake check)
- [x] `consensus/chain.py`: block reward split `(1 - pool_fraction)` to miner, `pool_fraction` to relay pool (equal distribution)
- [x] `config.json` + `config.py`: `relay.min_stake`, `relay.pool_fraction`, `relay.decay`
- [x] 6 relay TX checks in test suite

### Shipped (Phase 3b — gravity-weighted)
- [x] `ledger/state.py`: `gravity_centroid` (48-float EMA of block content coords), `record_gravity()`, `get_relay_weight()`
- [x] `distribute_relay_rewards()` weights by inverse hyperbolic proximity to gravity centroid
- [x] `consensus/chain.py`: `record_gravity()` called in `add_block()` and `reorg_to()` replay path
- [x] Gravity decay = `RELAY_DECAY` (0.99) per block

### Shipped (Phase 3c — relay heartbeat gossip)
- [x] `RELAY_HEARTBEAT = 17` message type
- [x] Periodic heartbeat broadcast in `refresh_loop()` with landmark and timestamp
- [x] `state.relay_last_seen` tracking
- [x] `handle_relay_heartbeat` handler registered in main.py
- [x] Config: `heartbeat_interval_seconds` (60.0), `heartbeat_timeout_seconds` (300.0)

---

## Phase 4 — Web Ingestion Pipeline ✅ Shipped

**Batch-embed web content into $\mathbb{B}^{48}$ and query by proximity.**

### Shipped (Phase 4a — hash-based embedding)
- [x] `ingestion/crawler.py` — async web fetcher (urllib in thread pool), HTML-to-text via stdlib `HTMLParser`, semaphore-concurrency
- [x] `ingestion/storage.py` — `CoordinateStore`: append-only JSONL, content-dedup by SHA256, `nearest()` by hyperbolic distance linear scan, numpy-optimized with pre-converted embeddings + `_defer_flush()` batching
- [x] `ingestion/pipeline.py` — `ingest_url()` → fetch → embed → store, `ingest_text()` → embed → store, `query_neighborhood()` → nearest stored items
- [x] `browser/viewport.py` — `ingest` (--url, --text), `neighborhood` (--query, --hash, -k), `list` subcommands
- [x] `config.json` — `ingestion.store_path`, `ingestion.crawler_timeout`, `ingestion.crawler_max_concurrency`, `ingestion.max_text_length`
- [x] 5 checks in test suite

### Shipped (Phase 4b — semantic embedding)
- [x] `embedding/semantic_embed.py`: `SemanticEmbedder` — sentence-transformers model → 384-dim → fixed random projection (seed 42) → 48-dim → normalize to 𝔹⁴⁸
- [x] Same `embed()`/`rho()` interface as `CreaseEmbed`; fallback to CreaseEmbed if model unavailable
- [x] `embedding.mode` config: `"semantic"` (default) or `"crease"`
- [x] `main.py`, `browser/viewport.py` use configured embedder
- [x] `requirements.txt`: `sentence-transformers>=3.0`

### Shipped (Phase 4c — batch crawl)
- [x] `ingestion/crawler.py`: `_LinkExtractor`, `_extract_links()`, `crawl_recursive(seed, max_pages, max_depth)` with same-domain filtering, depth tracking, visited-set dedup
- [x] `ingestion/pipeline.py`: `batch_crawl()` using `_defer_flush()` batching
- [x] `browser/viewport.py`: `batch-crawl` CLI subcommand (`--seed`, `--max-pages`, `--max-depth`)
- [x] `config.json` + `config.py`: `batch_crawl_max_pages` (50), `batch_crawl_max_depth` (2)
- [x] 6 ingestion checks in test suite (incl. `test_batch_crawl`)

---

## P2P Bug Fixes & Optimizations

- [x] `_discover_sender` calls `_touch_peer` (no false-stale on first refresh)
- [x] `all_peers()` returns real landmarks (PEX shares per-peer positions, not sender's)
- [x] `load_routing` type-guarded against corrupted JSON dicts
- [x] `broadcast()` with no coordinate capped at `PEX_COUNT` random peers
- [x] Legacy `KBucket`/`RoutingTable` removed from `p2p/routing.py`
- [x] `CoordinateStore`: pre-converted numpy embeddings + `_defer_flush()` batching

---

## Alignment Check

| Proposal | Current system | Status |
|----------|---------------|--------|
| Geodesic dedup | Bloom filter per coordinate, dedup by hash | ✅ Shipped |
| Proximity gossip | GeodesicTable nearest-peer routing | ✅ Shipped |
| Browser/AI viewport | CLI viewport.py — embed + render + ingest + neighborhood | ✅ Shipped |
| Gravity tax incentives | Relay registry + equal reward distribution | ✅ Phase 3a shipped |
| Gravity-weighted rewards | Coordinate gravity centroid + per-relay proximity weighting | ✅ Phase 3b shipped |
| Relay heartbeat gossip | Periodic RELAY_HEARTBEAT broadcast + last_seen tracking | ✅ Phase 3c shipped |
| Web ingestion | Ingest pipeline + coordinate store + CLI | ✅ Phase 4a shipped |
| Semantic embedding | Sentence-transformers + random projection → 𝔹⁴⁸ | ✅ Phase 4b shipped |
| Batch crawl mode | Recursive crawl with same-domain filtering | ✅ Phase 4c shipped |
| Legacy cleanup | KBucket/RoutingTable removed | ✅ Done |
