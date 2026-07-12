import asyncio
import logging
import re
import time
import urllib.request
import urllib.error
from html.parser import HTMLParser
from typing import Optional
from urllib.parse import urlparse, urljoin

logger = logging.getLogger("Crawler")


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self._text = []
        self._skip = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self._skip = True

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self._skip = False

    def handle_data(self, data):
        if not self._skip:
            self._text.append(data)

    def result(self) -> str:
        raw = " ".join(self._text)
        return re.sub(r"\s+", " ", raw).strip()


class _LinkExtractor(HTMLParser):
    def __init__(self, base_url: str):
        super().__init__()
        self.base_url = base_url
        self.links: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            for name, val in attrs:
                if name == "href" and val and not val.startswith("#"):
                    absolute = urljoin(self.base_url, val.split("#")[0])
                    self.links.append(absolute)


def _extract_title(html: str) -> str:
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
    return m.group(1).strip() if m else ""


def _html_to_text(html: str) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(html)
    except Exception:
        pass
    return parser.result()


def _extract_links(html: str, base_url: str) -> list[str]:
    parser = _LinkExtractor(base_url)
    try:
        parser.feed(html)
    except Exception:
        pass
    return parser.links


class WebCrawler:
    def __init__(self, max_concurrency: int = 5, request_timeout: float = 15.0):
        self.max_concurrency = max_concurrency
        self.request_timeout = request_timeout
        self._sem = asyncio.Semaphore(max_concurrency)

    async def fetch(self, url: str) -> Optional[dict]:
        async with self._sem:
            return await asyncio.get_event_loop().run_in_executor(None, self._fetch_sync, url)

    def _fetch_sync(self, url: str) -> Optional[dict]:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "PunoCalculus/1.0"})
            with urllib.request.urlopen(req, timeout=self.request_timeout) as resp:
                raw = resp.read()
            content_type = resp.headers.get("Content-Type", "")
            try:
                charset = "utf-8"
                if "charset=" in content_type:
                    charset = content_type.split("charset=")[-1].split(";")[0].strip()
                text = raw.decode(charset, errors="replace")
            except Exception:
                text = raw.decode("utf-8", errors="replace")
            is_html = "text/html" in content_type
            title = _extract_title(text) if is_html else ""
            body = _html_to_text(text) if is_html else text
            if not body.strip():
                return None
            result = {
                "url": url,
                "title": title or url,
                "body": body.strip()[:50000],
                "fetched_at": time.time(),
            }
            if is_html:
                result["_raw_html"] = text
            return result
        except (urllib.error.URLError, OSError, ValueError) as e:
            logger.warning(f"Failed to fetch {url}: {e}")
            return None

    async def fetch_multi(self, urls: list[str]) -> list[dict]:
        tasks = [self.fetch(u) for u in urls]
        results = await asyncio.gather(*tasks)
        return [r for r in results if r is not None]

    async def crawl_recursive(self, seed_url: str, max_pages: int = 50,
                               max_depth: int = 2) -> list[dict]:
        visited: set[str] = set()
        to_visit: list[tuple[str, int]] = [(seed_url, 0)]
        results: list[dict] = []
        seed_netloc = urlparse(seed_url).netloc

        while to_visit and len(visited) < max_pages:
            url, depth = to_visit.pop(0)
            if url in visited:
                continue
            visited.add(url)
            page = await self.fetch(url)
            if page is None:
                continue
            results.append(page)
            if depth < max_depth:
                links = _extract_links(page.get("_raw_html", ""), url) if "_raw_html" in page else []
                for link in links:
                    if link not in visited and urlparse(link).netloc == seed_netloc:
                        to_visit.append((link, depth + 1))
            page.pop("_raw_html", None)
        logger.info(f"Recursive crawl finished: {len(results)} pages from {seed_url}")
        return results
