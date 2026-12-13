from __future__ import annotations
from dataclasses import dataclass, asdict, field
from typing import Iterable
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
import re


@dataclass
class Article:
    title: str
    url: str
    source: str = ""
    published_at: str = ""
    snippet: str = ""
    provider: str = ""
    # how many other outlets covered the same event, and which ones
    also_covered: int = 0
    also_sources: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def normalize_url(url: str) -> str:
    try:
        raw = url.strip()
        if not raw:
            return ""
        parts = urlsplit(raw)
        # drop common tracking params
        q = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not k.lower().startswith("utm_") and k.lower() not in {"utm", "fbclid", "gclid", "gclsrc", "msclkid"}]
        clean = parts._replace(query=urlencode(q), fragment="")
        # normalize scheme/host
        scheme = clean.scheme.lower() or "https"
        netloc = clean.netloc.lower()
        path = clean.path.rstrip("/")
        if not netloc and not path:
            return ""
        if not netloc and path:
            # schemeless/relative URL - return trimmed raw rather than malformed https:///path
            return raw
        return urlunsplit((scheme, netloc, path, clean.query, ""))
    except Exception:
        return (url or "").strip()


def normalize_title(title: str) -> str:
    t = (title or "").lower().strip()
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def dedupe_articles(items: Iterable[Article]) -> list[Article]:
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    out: list[Article] = []
    for a in items:
        nu = normalize_url(a.url or "")
        nt = normalize_title(a.title or "")
        if not nu and not nt:
            continue
        if nu and nu in seen_urls:
            continue
        if nt and nt in seen_titles:
            continue
        if nu:
            seen_urls.add(nu)
        if nt:
            seen_titles.add(nt)
        # store normalized url
        out.append(
            Article(
                title=(a.title or "").strip(),
                url=nu or (a.url or "").strip(),
                source=a.source,
                published_at=a.published_at,
                snippet=a.snippet,
                provider=a.provider,
                also_covered=getattr(a, "also_covered", 0),
                also_sources=list(getattr(a, "also_sources", []) or []),
            )
        )
    return out


def cap_articles(items: list[Article], max_items: int) -> list[Article]:
    return items[: max(0, max_items)]
