from __future__ import annotations

import re
from datetime import datetime, date, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.models import Profile, Digest
from app.providers.base import Article, dedupe_articles, cap_articles
from app.providers.rss import fetch_rss
from app.providers.newsapi import fetch_newsapi
from app.providers.gnews import fetch_gnews
from app.ai import summarize_articles


def day_key(now: datetime, tz_name: str) -> date:
    tz = ZoneInfo(tz_name)
    return now.astimezone(tz).date()


def build_queries(interests: str, exclude: str = "") -> list[str]:
    # split on newlines/commas/semicolons
    raw = re.split(r"[\n,;]+", interests or "")
    terms = [t.strip() for t in raw if t.strip()]
    # dedupe while preserving order
    seen = set()
    queries: list[str] = []
    for t in terms:
        key = t.lower()
        if key in seen:
            continue
        seen.add(key)
        queries.append(t)
    if not queries:
        queries = ["top news"]
    # keep it small (one query per interest, cap to 5) to respect free tiers
    return queries[:5]


def get_or_create_profile(db: Session) -> Profile:
    p = db.get(Profile, 1)
    if not p:
        p = Profile(id=1, interests="", exclude="")
        db.add(p)
        db.commit()
        db.refresh(p)
    return p


def fetch_all_providers(queries: list[str], settings: Any) -> list[Article]:
    items: list[Article] = []
    for q in queries:
        # RSS always on (no key)
        try:
            items.extend(fetch_rss(q))
        except Exception:
            pass
        if getattr(settings, "newsapi_key", ""):
            try:
                items.extend(fetch_newsapi(q, settings.newsapi_key, max_items=settings.max_articles))
            except Exception:
                pass
        if getattr(settings, "gnews_key", ""):
            try:
                items.extend(fetch_gnews(q, settings.gnews_key, max_items=settings.max_articles))
            except Exception:
                pass
    return items


def _merge_relevance(articles: list[Article], relevant: list[dict]) -> list[dict]:
    by_url = {a.url: a for a in articles}
    out: list[dict] = []
    for r in relevant or []:
        url = (r.get("url") or "").strip()
        base = by_url.get(url)
        if not base:
            # try loose match by title
            title = (r.get("title") or "").strip().lower()
            base = next((a for a in articles if a.title.lower() == title), None)
        if base:
            d = base.to_dict()
            d["why_relevant"] = (r.get("why_relevant") or "").strip()
            out.append(d)
    return out


def run_digest(db: Session, settings: Any, now: datetime | None = None, force: bool = False) -> dict:
    now = now or datetime.now(timezone.utc)
    dkey = day_key(now, settings.timezone)

    existing = db.query(Digest).filter_by(date=dkey).one_or_none()
    if existing and not force:
        return digest_to_dict(existing)

    profile = get_or_create_profile(db)
    queries = build_queries(profile.interests, profile.exclude)
    raw = fetch_all_providers(queries, settings)
    items = cap_articles(dedupe_articles(raw), settings.max_articles)

    status = "ok"
    summary = ""
    selected: list[dict] = []
    error = None
    model_used = settings.llm_model

    try:
        result = summarize_articles(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            interests=profile.interests,
            exclude=profile.exclude,
            articles=[a.to_dict() for a in items],
        )
        summary = (result.get("summary") or "").strip()
        selected = _merge_relevance(items, result.get("relevant") or [])
    except Exception as e:
        status = "error"
        error = str(e)
        # fallback: keep raw (undecorated) list so the day's record isn't lost
        summary = "AI summarization failed. Showing unfiltered articles."
        selected = [a.to_dict() for a in items]

    if existing:
        row = existing
    else:
        row = Digest(date=dkey)
        db.add(row)

    row.status = status
    row.summary = summary
    row.articles = selected
    row.raw_count = len(items)
    row.selected_count = len(selected)
    row.model_used = model_used
    row.error = error
    db.commit()
    db.refresh(row)
    return digest_to_dict(row)


def digest_to_dict(row: Digest) -> dict:
    return {
        "date": row.date.isoformat(),
        "status": row.status,
        "summary": row.summary,
        "articles": row.articles or [],
        "raw_count": row.raw_count,
        "selected_count": row.selected_count,
        "model_used": row.model_used,
        "error": row.error,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }
