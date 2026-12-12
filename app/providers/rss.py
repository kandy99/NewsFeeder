from __future__ import annotations
from urllib.parse import quote_plus
import feedparser
import httpx

from app.providers.base import Article

GOOGLE_NEWS_RSS = "https://news.google.com/rss/search?q={query}&hl=en-IN&gl=IN&ceid=IN:en"


def build_google_news_url(query: str) -> str:
    return GOOGLE_NEWS_RSS.format(query=quote_plus(query))


def parse_rss_entries(content: bytes, provider: str = "rss") -> list[Article]:
    feed = feedparser.parse(content)
    items: list[Article] = []
    for e in feed.entries:
        title = (getattr(e, "title", "") or "").strip()
        link = (getattr(e, "link", "") or "").strip()
        if not title or not link:
            continue
        published = (getattr(e, "published", "") or getattr(e, "updated", "") or "").strip()
        summary = (getattr(e, "summary", "") or getattr(e, "description", "") or "").strip()
        source = ""
        if hasattr(e, "source") and getattr(e.source, "title", None):
            source = e.source.title
        items.append(Article(title=title, url=link, source=source, published_at=published, snippet=summary, provider=provider))
    return items


def fetch_rss(query: str, timeout: float = 15.0) -> list[Article]:
    url = build_google_news_url(query)
    resp = httpx.get(url, timeout=timeout, follow_redirects=True, headers={"User-Agent": "news-digest/1.0"})
    resp.raise_for_status()
    return parse_rss_entries(resp.content, provider="rss")
