"""Viewport — CLI for navigating the Deterministic Hyperbolic Manifold.

Usage:
    python -m browser.viewport "query text"
    python -m browser.viewport -i
    python -m browser.viewport --file path/to/content.txt
    python -m browser.viewport ingest --url https://example.com
    python -m browser.viewport ingest --text "hello world"
    python -m browser.viewport neighborhood --query "something interesting"
    python -m browser.viewport neighborhood --hash <content_hash>
    python -m browser.viewport list
"""

import argparse
import sys

import numpy as np

from core.crease_embed import CreaseEmbed
from core.hyperbolic import distance
from config import EMBEDDING_MODE, EMBEDDING_MODEL_NAME
from ingestion.pipeline import IngestionPipeline

EMBED_DIM = 48
C0 = np.zeros(EMBED_DIM, dtype=np.float32)


def _embedder():
    if EMBEDDING_MODE == "semantic":
        try:
            from embedding import SemanticEmbedder
            return SemanticEmbedder(model_name=EMBEDDING_MODEL_NAME)
        except Exception:
            pass
    return CreaseEmbed()


def summarize(content: str) -> dict:
    embedder = _embedder()
    p = np.asarray(embedder.embed(content), dtype=np.float32)
    rho = embedder.rho(content)
    nov = float(distance(p, C0))
    norm = float(np.linalg.norm(p))
    safe = content.replace("\ufeff", "").encode("ascii", errors="replace").decode("ascii")
    return {
        "content": safe[:120] + ("..." if len(safe) > 120 else ""),
        "norm": round(norm, 4),
        "rho": round(rho, 4),
        "novelty": round(nov, 4),
        "coordinate": [round(float(v), 6) for v in p[:6]] + ["..."],
    }


def render(summary: dict):
    print("=" * 60)
    print("  PUNO CALCULUS — Hyperbolic Viewport")
    print("=" * 60)
    print(f"  Content:  {summary['content']}")
    print(f"  Norm:     {summary['norm']}")
    print(f"  Rho:      {summary['rho']}  (mining difficulty)")
    print(f"  Novelty:  {summary['novelty']}  (distance from C0)")
    print(f"  Coord:    [{', '.join(str(v) for v in summary['coordinate'][:6])}, ...]")
    print("-" * 60)
    if summary["rho"] >= 0.46:
        print("  >> MINEABLE — above target_rho threshold")
    elif summary["rho"] >= 0.42:
        print("  >> NEAR MINEABLE — slightly below target_rho")
    else:
        print("  >> COMMON — below mining threshold")
    if summary["norm"] < 0.3:
        print("  >> NEAR ORIGIN — close to C0 (high entropy)")
    elif summary["norm"] < 0.6:
        print("  >> MID BALL — moderate specificity")
    else:
        print("  >> NEAR BOUNDARY — highly specific content")
    print("=" * 60)


def cmd_ingest(args):
    import asyncio
    pipe = IngestionPipeline()
    if args.url:
        result = asyncio.run(pipe.ingest_url(args.url))
        if result is None:
            print(f"Failed to ingest {args.url}")
            return
        print(f"Ingested: {result['title']}")
        print(f"  Hash:  {result['hash']}")
        print(f"  Rho:   {result['rho']:.4f}")
        print(f"  Coord: [{', '.join(f'{v:.4f}' for v in result['embedding'][:4])}, ...]")
    elif args.text:
        result = asyncio.run(pipe.ingest_text(args.text, source=args.label or ""))
        print(f"Ingested text")
        print(f"  Hash:  {result['hash']}")
        print(f"  Rho:   {result['rho']:.4f}")
    pipe.store.flush()


def cmd_batch_crawl(args):
    import asyncio
    pipe = IngestionPipeline()
    results = asyncio.run(pipe.batch_crawl(args.seed, max_pages=args.max_pages, max_depth=args.max_depth))
    if not results:
        print("No pages ingested.")
        return
    print(f"Ingested {len(results)} pages from {args.seed}:")
    print(f"{'Hash':<20}  {'Rho':>6}  {'Title':<50}")
    print("-" * 78)
    for r in results:
        print(f"{r['hash'][:18]:<20}  {r['rho']:>6.4f}  {r['title'][:50]:<50}")


def cmd_neighborhood(args):
    embedder = _embedder()
    pipe = IngestionPipeline()
    if args.hash:
        for item in pipe.store._items:
            if item["hash"] == args.hash:
                query = item["embedding"]
                break
        else:
            print(f"Hash {args.hash} not found in store")
            return
    else:
        query = embedder.embed(args.query)
    results = pipe.store.nearest(query, k=args.k)
    if not results:
        print("No stored content yet. Use `ingest --url` or `ingest --text` first.")
        return
    print(f"{'Distance':>10}  {'Rho':>6}  {'Title':<50}")
    print("-" * 70)
    for r in results:
        title = r.get("metadata", {}).get("title", "") or r.get("metadata", {}).get("source", "")[:50]
        print(f"{r['distance']:>10.4f}  {r['rho']:>6.4f}  {title[:50]:<50}")


def cmd_list(args):
    pipe = IngestionPipeline()
    count = pipe.store.count()
    if count == 0:
        print("Store is empty. Use `ingest --url` or `ingest --text` to add content.")
        return
    print(f"{'Hash':<12}  {'Rho':>6}  {'Title':<50}")
    print("-" * 70)
    for item in pipe.store._items:
        h = item["hash"][:12]
        r = item["rho"]
        t = item.get("metadata", {}).get("title", "")[:50]
        print(f"{h:<12}  {r:>6.4f}  {t:<50}")


def interactive():
    print("Puno Calculus Browser (type 'q' to quit)")
    while True:
        try:
            q = input("\nquery> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q or q == "q":
            break
        render(summarize(q))


def main():
    parser = argparse.ArgumentParser(description="Puno Calculus Hyperbolic Viewport")
    sub = parser.add_subparsers(dest="command")

    p_ingest = sub.add_parser("ingest", help="Ingest web content or text")
    p_ingest.add_argument("--url", type=str, help="URL to fetch and ingest")
    p_ingest.add_argument("--text", type=str, help="Raw text to ingest")
    p_ingest.add_argument("--label", type=str, default="", help="Label for text source")

    p_batch = sub.add_parser("batch-crawl", help="Recursively crawl and ingest a domain")
    p_batch.add_argument("--seed", type=str, required=True, help="Seed URL to start crawling from")
    p_batch.add_argument("--max-pages", type=int, default=50, help="Maximum pages to ingest")
    p_batch.add_argument("--max-depth", type=int, default=2, help="Maximum crawl depth")

    p_neighbor = sub.add_parser("neighborhood", help="Query nearest neighbors in 𝔹⁴⁸")
    p_neighbor.add_argument("--query", type=str, default="", help="Query text")
    p_neighbor.add_argument("--hash", type=str, default="", help="Content hash to query around")
    p_neighbor.add_argument("-k", type=int, default=10, help="Number of neighbors")

    sub.add_parser("list", help="List all ingested content")

    parser.add_argument("query", nargs="*", help="Natural language query")
    parser.add_argument("-i", "--interactive", action="store_true", help="Interactive mode")
    parser.add_argument("-f", "--file", type=str, help="Path to a content file")

    args = parser.parse_args()

    if args.command == "ingest":
        cmd_ingest(args)
    elif args.command == "batch-crawl":
        cmd_batch_crawl(args)
    elif args.command == "neighborhood":
        cmd_neighborhood(args)
    elif args.command == "list":
        cmd_list(args)
    elif args.interactive:
        interactive()
    elif args.file:
        with open(args.file, "r", encoding="utf-8-sig", errors="replace") as fh:
            content = fh.read()
        render(summarize(content))
    elif args.query:
        render(summarize(" ".join(args.query)))
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
