"""Tests for the Phase 4 Web Ingestion Pipeline.
"""

import asyncio
import os
import sys
import tempfile
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ingestion.crawler import WebCrawler, _html_to_text, _extract_title
from ingestion.storage import CoordinateStore
from ingestion.pipeline import IngestionPipeline


@pytest.mark.asyncio
async def test_store():
    with tempfile.NamedTemporaryFile(mode="w", suffix=".jsonl", delete=False) as f:
        path = f.name
    try:
        store = CoordinateStore(path=path)
        emb = [0.1] * 48
        h1 = store.store("hello world", emb, 0.42, {"title": "hello"})
        h2 = store.store("goodbye world", [0.5] * 48, 0.38, {"title": "goodbye"})
        assert store.count() == 2, f"Expected 2, got {store.count()}"
        assert h1 != h2
        h1b = store.store("hello world", emb, 0.42, {"title": "hello"})
        assert h1b == h1
        assert store.count() == 2
        results = store.nearest([0.1] * 48, k=1)
        assert len(results) == 1
        assert results[0]["rho"] == 0.42
        store.flush()
        store2 = CoordinateStore(path=path)
        assert store2.count() == 2
        print("  [OK] Store write / dedup / nearest / persist")
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def test_html_to_text():
    html = "<html><head><title>Test</title></head><body><p>Hello <b>world</b></p><script>var x=1;</script></body></html>"
    text = _html_to_text(html)
    assert "Hello" in text
    assert "world" in text
    assert "var x" not in text
    print("  [OK] HTML to text extraction")


def test_extract_title():
    html = "<html><head><title>My Title</title></head><body>...</body></html>"
    assert _extract_title(html) == "My Title"
    assert _extract_title("<html><body>no title</body></html>") == ""
    print("  [OK] Title extraction")


@pytest.mark.asyncio
async def test_pipeline():
    with tempfile.NamedTemporaryFile(mode="w", suffix=".jsonl", delete=False) as f:
        path = f.name
    try:
        store = CoordinateStore(path=path)
        pipe = IngestionPipeline(store=store)
        r1 = await pipe.ingest_text("hello world this is test one", source="t1")
        r2 = await pipe.ingest_text("goodbye world this is test two", source="t2")
        assert store.count() == 2, f"Expected 2 got {store.count()}"
        assert r1["hash"] != r2["hash"]
        r1b = await pipe.ingest_text("hello world this is test one", source="t1")
        assert r1b["hash"] == r1["hash"]
        assert store.count() == 2
        results = pipe.query_neighborhood("some query", k=5)
        assert len(results) == 2
        assert results[0]["distance"] <= results[1]["distance"]
        print("  [OK] Pipeline ingest / dedup / neighborhood")
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


@pytest.mark.asyncio
async def test_crawler():
    crawler = WebCrawler()
    result = await crawler.fetch("https://www.example.com")
    if result is not None:
        assert "body" in result and len(result["body"]) > 0
        assert "title" in result
        assert result["url"] == "https://www.example.com"
        print("  [OK] Crawler fetch example.com")
    else:
        print("  [SKIP] Crawler fetch (network unavailable)")


@pytest.mark.asyncio
async def test_batch_crawl():
    from ingestion.crawler import _extract_links, _LinkExtractor
    html = '<html><body><a href="/page1">one</a><a href="https://other.com/x">external</a><a href="#frag">frag</a></body></html>'
    links = _extract_links(html, "https://example.com")
    assert "https://example.com/page1" in links
    assert "https://other.com/x" in links
    assert "https://example.com/#frag" not in links
    print("  [OK] _extract_links basic extraction")
    pipe = IngestionPipeline()
    crawler = pipe.crawler
    result = await crawler.crawl_recursive("https://www.example.com", max_pages=3, max_depth=1)
    assert len(result) >= 1
    assert result[0]["url"] == "https://www.example.com"
    assert "body" in result[0]
    print(f"  [OK] crawl_recursive fetched {len(result)} page(s) from example.com")


async def run():
    print("=== Ingestion Tests ===")
    test_html_to_text()
    test_extract_title()
    await test_store()
    await test_pipeline()
    await test_crawler()
    await test_batch_crawl()
    print("\n=== ALL INGESTION CHECKS PASSED ===")


if __name__ == "__main__":
    asyncio.run(run())
