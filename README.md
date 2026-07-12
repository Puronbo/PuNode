# PuNode — Puno Calculus

Decentralized P2P distributed inference network with hyperbolic-geometry consensus, Ed25519 messaging, trustless fraud proofs, and a web ingestion pipeline.

All content is embedded as a point in the Poincaré ball $\mathbb{B}^{48}$ (constant negative curvature $-1$). Mining, consensus clustering, routing, and fraud detection all derive from hyperbolic distance.

## Architecture

```
                    ┌───────────────────────────────┐
                    │         P2P Layer              │  TLS 1.3, Ed25519, GeodesicTable routing
                    │  p2p/{p2p_node,protocol,       │  CoordinateBloomFilter dedup, PEX, heartbeat
                    │    routing,crypto,bloom}.py    │
                    └────────┬──────────────────────┘
                             │
                    ┌────────▼────────────┐
                    │   Core Geometry      │  Poincaré ball 𝔹⁴⁸ math engine
                    │  core/{hyperbolic,   │  content→𝔹⁴⁸ embedding (CreaseEmbed/SemanticEmbedder)
                    │    crease_embed,     │
                    │    engine}.py        │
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
                    │    Fraud Handler     │  K-of-N slashing, consensus cosine override
                    │   handlers/fraud.py  │
                    └─────────────────────┘

                    ┌─────────────────────┐
                    │  Browser / Viewport  │  CLI: embed → 𝔹⁴⁸ → render + ingest + neighborhood
                    │  browser/viewport.py │
                    └─────────────────────┘

                    ┌─────────────────────┐
                    │  Ingestion Pipeline  │  Web fetch → HTML extract → embed → store → query
                    │  ingestion/          │  Recursive batch crawl mode included
                    └─────────────────────┘
```

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Run the network node
python main.py

# CLI viewport — query content in 𝔹⁴⁸
python -m browser.viewport "your query here"
python -m browser.viewport -i                         # interactive mode
python -m browser.viewport --file path/to/content.txt

# Ingest web content
python -m browser.viewport ingest --url https://example.com
python -m browser.viewport ingest --text "hello world"

# Batch crawl a domain (recursive, same-domain only)
python -m browser.viewport batch-crawl --seed https://example.com --max-pages 50 --max-depth 2

# Find nearest neighbors in ingested content
python -m browser.viewport neighborhood --query "something interesting"
python -m browser.viewport neighborhood --hash <content_hash> -k 10

# List all ingested content
python -m browser.viewport list
```

## Embedding

Two modes (set in `config.json`):

- **`"semantic"`** (default): sentence-transformers (`all-MiniLM-L6-v2`) → 384-dim → random projection (seed 42) → 48-dim → map to 𝔹⁴⁸. Semantically similar content maps to nearby coordinates.
- **`"crease"`**: hash-based deterministic embedding (SHA256 → seeded RNG → tangent vector → 𝔹⁴⁸). Same content → same coordinate across all nodes, zero dependencies.

## Key Concepts

| Concept | Definition |
|---------|-----------|
| $\mathbb{B}^{48}$ | Poincaré ball of dimension 48 (open unit ball with hyperbolic metric) |
| $C_0$ | Origin — absolute anchor representing maximal entropy |
| `rho(content)` | $1 / (1 + d(embed(C), C_0))$ — mining difficulty target (≥0.46 to mine) |
| `novelty(v)` | $d(v, C_0)$ — hyperbolic distance from origin |
| `consensus` | `gyro_mean` of agreeing inference results (Einstein midpoint) |
| `gravity_centroid` | EMA of block-content coordinates — relay rewards weighted by proximity |

## Configuration

All tunable parameters in `config.json`:

- **Mining**: `target_rho`, `max_nonce`
- **Consensus**: `block_reward` (10.0), `max_reorg_depth` (100), `max_block_txs` (1000)
- **P2P**: `pex_count` (8), `refresh_interval` (30s), `stale_after` (120s)
- **Fraud**: K-of-N slashing (`slash_corroboration_k: 3`, `slash_percent: 0.1`)
- **Relay**: `pool_fraction` (0.1), `heartbeat_interval` (60s), `decay` (0.99)
- **Embedding**: `mode` (semantic/crease), `model_name`
- **Ingestion**: `batch_crawl_max_pages` (50), `batch_crawl_max_depth` (2)

## Testing

```bash
# Pytest suite (24 tests)
python -m pytest tests/ -v

# Standalone suites
python tests/test_units.py        # 17 unit checks
python tests/test_ledger.py       # 15 ledger checks
python tests/test_reorg.py        # 6 reorg checks
python tests/test_fraud_proof.py  # 21 fraud proof checks
python tests/test_ingestion.py    # 6 ingestion checks
python tests/test_p2p_integration.py  # 4 P2P integration checks
```

## Project Structure

```
core/hyperbolic.py          Poincaré ball math
core/crease_embed.py        Hash-based content embedding
core/engine.py              Novelty engine
consensus/chain.py          Fork choice, validation, reorg
consensus/miner.py          PoW miner (rho search)
inference/aggregator.py     Hyperbolic clustering aggregator
ledger/state.py             Dual-pool accounts, relay registry
p2p/p2p_node.py             P2P networking, geodesic routing
ingestion/crawler.py        Async web fetcher + recursive batch crawl
ingestion/storage.py        JSONL coordinate store, nearest-neighbor scan
ingestion/pipeline.py       Fetch → embed → store → query pipeline
embedding/semantic_embed.py Sentence-transformer → 𝔹⁴⁸ (optional)
browser/viewport.py         CLI viewport
handlers/fraud.py           K-of-N fraud proof handler
```

## License

MIT
