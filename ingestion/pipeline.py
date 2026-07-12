import logging
import time
from typing import Optional

from core.crease_embed import CreaseEmbed
from .crawler import WebCrawler
from .storage import CoordinateStore

logger = logging.getLogger("Pipeline")


class IngestionPipeline:
    def __init__(self, embedder: Optional[CreaseEmbed] = None,
                 store: Optional[CoordinateStore] = None,
                 crawler: Optional[WebCrawler] = None):
        self.embedder = embedder or CreaseEmbed()
        self.store = store or CoordinateStore()
        self.crawler = crawler or WebCrawler()

    async def ingest_url(self, url: str) -> Optional[dict]:
        result = await self.crawler.fetch(url)
        if result is None:
            return None
        embedding = self.embedder.embed(result["body"])
        rho = self.embedder.rho(result["body"])
        content_hash = self.store.store(
            text=result["body"],
            embedding=embedding,
            rho=rho,
            metadata={
                "source": "url",
                "url": url,
                "title": result.get("title", ""),
                "fetched_at": result.get("fetched_at", time.time()),
            },
        )
        logger.info(f"Ingested {url} -> rho={rho:.4f} hash={content_hash[:12]}")
        return {
            "hash": content_hash,
            "url": url,
            "title": result.get("title", ""),
            "rho": rho,
            "embedding": embedding,
        }

    async def ingest_text(self, text: str, source: str = "") -> dict:
        embedding = self.embedder.embed(text)
        rho = self.embedder.rho(text)
        content_hash = self.store.store(
            text=text,
            embedding=embedding,
            rho=rho,
            metadata={
                "source": "text",
                "title": source or text[:60],
                "ingested_at": time.time(),
            },
        )
        logger.info(f"Ingested text{ ' (' + source + ')' if source else ''} -> rho={rho:.4f}")
        return {
            "hash": content_hash,
            "source": source,
            "rho": rho,
            "embedding": embedding,
        }

    async def batch_crawl(self, seed_url: str, max_pages: int = 50,
                           max_depth: int = 2) -> list[dict]:
        pages = await self.crawler.crawl_recursive(seed_url, max_pages, max_depth)
        results = []
        with self.store._defer_flush():
            for page in pages:
                embedding = self.embedder.embed(page["body"])
                rho = self.embedder.rho(page["body"])
                content_hash = self.store.store(
                    text=page["body"],
                    embedding=embedding,
                    rho=rho,
                    metadata={
                        "source": "url",
                        "url": page["url"],
                        "title": page.get("title", ""),
                        "fetched_at": page.get("fetched_at", time.time()),
                    },
                )
                results.append({
                    "hash": content_hash,
                    "url": page["url"],
                    "title": page.get("title", ""),
                    "rho": rho,
                })
        logger.info(f"Batch crawl ingested {len(results)} pages from {seed_url}")
        return results

    def query_neighborhood(self, text: str, k: int = 10) -> list[dict]:
        embedding = self.embedder.embed(text)
        return self.store.nearest(embedding, k=k)
