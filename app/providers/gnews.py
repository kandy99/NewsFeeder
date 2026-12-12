from __future__ import annotations
import httpx
from app.providers.base import Article

GNEWS_URL = "https://gnews.io/api/v4/search"


def parse_gnews(payload: dict) -> list[Article]:
    out: list[Article] = []
    for a in payload.get("articles") or []:
        title = (a.get("title") or "").strip()
        url = (a.get("url") or "").strip()
        if not title or not url:
            continue
        source = ((a.get("source") or {}).get("name") or "").strip()
        published = (a.get("publishedAt") or "").strip()
        snippet = (a.get("description") or a.get("content") or "").strip()
        out.append(Article(title=title, url=url, source=source, published_at=published, snippet=snippet, provider="gnews"))
    return out


def fetch_gnews(query: str, api_key: str, max_items: int = 100, timeout: float = 15.0) -> list[Article]:
    params = {"q": query, "max": min(max_items, 100), "lang": "en", "apikey": api_key}
    resp = httpx.get(GNEWS_URL, params=params, timeout=timeout)
    resp.raise_for_status()
    return parse_gnews(resp.json())
