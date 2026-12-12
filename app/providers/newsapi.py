from __future__ import annotations
import httpx
from app.providers.base import Article

NEWSAPI_URL = "https://newsapi.org/v2/everything"


def parse_newsapi(payload: dict) -> list[Article]:
    out: list[Article] = []
    for a in payload.get("articles") or []:
        title = (a.get("title") or "").strip()
        url = (a.get("url") or "").strip()
        if not title or not url:
            continue
        source = ((a.get("source") or {}).get("name") or "").strip()
        published = (a.get("publishedAt") or "").strip()
        snippet = (a.get("description") or a.get("content") or "").strip()
        out.append(Article(title=title, url=url, source=source, published_at=published, snippet=snippet, provider="newsapi"))
    return out


def fetch_newsapi(query: str, api_key: str, max_items: int = 100, timeout: float = 15.0) -> list[Article]:
    params = {"q": query, "pageSize": min(max_items, 100), "sortBy": "publishedAt", "language": "en"}
    resp = httpx.get(NEWSAPI_URL, params=params, headers={"X-Api-Key": api_key}, timeout=timeout)
    resp.raise_for_status()
    return parse_newsapi(resp.json())
