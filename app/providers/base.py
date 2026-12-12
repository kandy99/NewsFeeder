from __future__ import annotations
from dataclasses import dataclass, asdict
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

    def to_dict(self) -> dict:
        return asdict(self)


def normalize_url(url: str) -> str:
    try:
        parts = urlsplit(url.strip())
        # drop common tracking params
        q = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not k.lower().startswith("utm_") and k.lower() not in {"fbclid", "gclid"}]
        clean = parts._replace(query=urlencode(q), fragment="")
        # normalize scheme/host
        scheme = clean.scheme.lower() or "https"
        netloc = clean.netloc.lower()
        return urlunsplit((scheme, netloc, clean.path.rstrip("/"), clean.query, ""))
    except Exception:
        return url.strip()


def normalize_title(title: str) -> str:
    t = title.lower().strip()
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def dedupe_articles(items: Iterable[Article]) -> list[Article]:
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    out: list[Article] = []
    for a in items:
        nu = normalize_url(a.url)
        nt = normalize_title(a.title)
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
        out.append(Article(title=a.title.strip(), url=nu or a.url.strip(), source=a.source, published_at=a.published_at, snippet=a.snippet, provider=a.provider))
    return out


def cap_articles(items: list[Article], max_items: int) -> list[Article]:
    return items[: max(0, max_items)]
