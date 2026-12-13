from __future__ import annotations

import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, date, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app import jobs
from app.models import Profile, Digest
from app.providers.base import Article, dedupe_articles, cap_articles, recent_only
from app.providers.rss import fetch_rss
from app.providers.newsapi import fetch_newsapi
from app.providers.gnews import fetch_gnews
from app.ai import summarize_articles, dedupe_stories, fallback_chain, reset_exhausted

logger = logging.getLogger(__name__)
from app.clustering import collapse_articles, collapse_story_dicts, merge_editor_groups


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


FETCH_WORKERS = 6
# Google News sometimes answers a feed with an error or an empty page. One
# retry is cheap and stops a single bad answer from shrinking the digest.
FETCH_ATTEMPTS = 2


def fetch_all_providers(queries: list[str], settings: Any) -> list[Article]:
    """Fetch every feed at the same time.

    Waiting for the feeds one by one made the run slow: a slow query added its
    whole timeout to all the others.
    """
    feeds: list[tuple[str, str]] = []
    for q in queries:
        # RSS always on (no key)
        feeds.append(("rss", q))
        if getattr(settings, "newsapi_key", ""):
            feeds.append(("newsapi", q))
        if getattr(settings, "gnews_key", ""):
            feeds.append(("gnews", q))

    def run(job: tuple[str, str]) -> tuple[list[Article], Exception | None]:
        kind, q = job
        error: Exception | None = None
        for attempt in range(FETCH_ATTEMPTS):
            try:
                if kind == "rss":
                    return fetch_rss(q), None
                if kind == "newsapi":
                    return (
                        fetch_newsapi(
                            q, settings.newsapi_key, max_items=settings.max_articles
                        ),
                        None,
                    )
                return (
                    fetch_gnews(
                        q, settings.gnews_key, max_items=settings.max_articles
                    ),
                    None,
                )
            except Exception as e:  # a dead feed must not stop the others
                error = e
                if attempt + 1 < FETCH_ATTEMPTS:
                    time.sleep(0.8)
        return [], error

    if not feeds:
        return []
    items: list[Article] = []
    report: list[dict] = []
    with ThreadPoolExecutor(max_workers=FETCH_WORKERS) as pool:
        for (kind, q), (part, error) in zip(feeds, pool.map(run, feeds)):
            items.extend(part)
            report.append(
                {
                    "provider": kind,
                    "query": q,
                    "count": len(part),
                    "error": str(error)[:200] if error else "",
                }
            )
            if error:
                logger.warning(
                    "feed %s %r failed after %d tries: %s",
                    kind,
                    q,
                    FETCH_ATTEMPTS,
                    error,
                )
            else:
                logger.info("feed %s %r gave %d articles", kind, q, len(part))
    jobs.set_feeds(report)
    return items


# One line per story: a long reason turns the list back into a wall of text.
WHY_MAX = 200


IMPORTANCE_MIN, IMPORTANCE_MAX = 1, 5
# A digest of 70 stories is a pile again. Keep the top ones.
MAX_STORIES = 12
CONFIDENCE_MIN, CONFIDENCE_MAX = 0, 100


def _whole_score(value: Any, low: int, high: int, default: int) -> int:
    """Keep a model score inside its range, and use the default for junk."""
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def _merge_relevance(
    articles: list[Article],
    relevant: list[dict],
    limit: int | None = MAX_STORIES,
) -> list[dict]:
    """Attach the model's reason to the real article. The model answers with an id."""
    by_url = {a.url: a for a in articles}
    seen: set[str] = set()
    out: list[dict] = []
    for r in relevant or []:
        base = None
        idx = r.get("id")
        if isinstance(idx, int) and 0 <= idx < len(articles):
            base = articles[idx]
        if base is None:
            url = (r.get("url") or "").strip()
            base = by_url.get(url)
        if base is None:
            title = (r.get("title") or "").strip().lower()
            base = next((a for a in articles if a.title.lower() == title), None)
        if base is None or base.url in seen:
            continue
        seen.add(base.url)
        d = base.to_dict()
        why = (r.get("why_relevant") or "").strip()
        if len(why) > WHY_MAX:
            why = why[: WHY_MAX - 1].rstrip(" ,;:") + "…"
        d["why_relevant"] = why
        d["importance"] = _whole_score(r.get("importance"), IMPORTANCE_MIN, IMPORTANCE_MAX, 3)
        d["confidence"] = _whole_score(r.get("confidence"), CONFIDENCE_MIN, CONFIDENCE_MAX, 50)
        out.append(d)
    # the reader sees the important stories first, and only the best of them
    out.sort(key=lambda d: (d["importance"], d["confidence"]), reverse=True)
    return out[:limit] if limit is not None else out


SUMMARY_MAX = 600


def shorten_summary(text: str, limit: int = SUMMARY_MAX) -> str:
    """Keep the overview short: cut at a sentence end once it gets long."""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    if end > 120:
        return cut[: end + 1].strip()
    return cut.rstrip() + "…"


LLM_BATCH_SIZE = 10


# Free tiers allow a few requests at once. Batches run side by side, so ten
# batches take about three rounds instead of ten.
LLM_WORKERS = 4


def summarize_articles_batched(
    *,
    base_url: str,
    api_key: str,
    model: str,
    interests: str,
    exclude: str,
    articles: list[dict],
    fallbacks: list[dict] | None = None,
) -> dict:
    """Ask the LLM about small batches, so free-tier request size limits hold."""
    chunks: list[tuple[int, list[dict]]] = []
    for start_at in range(0, len(articles), LLM_BATCH_SIZE):
        # stable ids save prompt tokens: the model sends an id back, not a URL
        chunk = [
            {**a, "id": i}
            for i, a in enumerate(
                articles[start_at : start_at + LLM_BATCH_SIZE], start=start_at
            )
        ]
        chunks.append((start_at, chunk))

    def run(item: tuple[int, list[dict]]) -> tuple[int, dict | None, str | None]:
        start_at, chunk = item
        try:
            return (
                start_at,
                summarize_articles(
                    base_url=base_url,
                    api_key=api_key,
                    model=model,
                    interests=interests,
                    exclude=exclude,
                    articles=chunk,
                ),
                None,
            )
        except Exception as e:
            # The main model is full or refusing: try the next model/provider.
            error = str(e)
            for alt in fallbacks or []:
                try:
                    return (
                        start_at,
                        summarize_articles(
                            base_url=alt["base_url"],
                            api_key=alt["api_key"],
                            model=alt["model"],
                            interests=interests,
                            exclude=exclude,
                            articles=chunk,
                        ),
                        None,
                    )
                except Exception as alt_err:
                    error = str(alt_err)
            return start_at, None, error

    if len(chunks) <= 1:
        results = [run(c) for c in chunks]
    else:
        with ThreadPoolExecutor(max_workers=LLM_WORKERS) as pool:
            results = list(pool.map(run, chunks))
    results.sort(key=lambda r: r[0])  # keep the day's order in the summary

    summaries: list[str] = []
    relevant: list[dict] = []
    errors: list[str] = []
    for _start, result, error in results:
        if result is None:
            errors.append(error or "the model did not answer")
            continue
        text = (result.get("summary") or "").strip()
        if text:
            summaries.append(text)
        relevant.extend(result.get("relevant") or [])

    if not summaries and errors:
        raise RuntimeError(errors[0])
    return {"summary": shorten_summary(" ".join(summaries)), "relevant": relevant}


# The editor only needs enough candidates to fill the digest. Keeping this
# small holds the final prompt inside free-tier token limits.
EDITOR_MAX_CANDIDATES = 40


def _editor_stories(selected: list[dict]) -> list[dict]:
    """Compact candidate list for the final event-grouping call."""
    return [
        {
            "id": i,
            "title": (story.get("title") or "")[:120],
            "source": (story.get("source") or "")[:60],
            "importance": story.get("importance"),
            "confidence": story.get("confidence"),
        }
        for i, story in enumerate(selected)
    ]


def finalize_stories(
    selected: list[dict],
    *,
    settings: Any,
    summary: str,
) -> tuple[list[dict], str]:
    """Remove same-event candidates and keep the most important events.

    The per-batch model calls cannot see duplicates that landed in different
    batches. One small final call sees all candidates at once and groups them
    by event. If that call fails, a deterministic pass still removes obvious
    duplicates, so a provider hiccup never leaves the duplicate wall behind.
    """
    if len(selected) <= 1:
        return selected[:MAX_STORIES], summary

    if len(selected) >= 3:
        try:
            candidates = selected[:EDITOR_MAX_CANDIDATES]
            try:
                result = dedupe_stories(
                    base_url=settings.llm_base_url,
                    api_key=settings.llm_api_key,
                    model=settings.llm_model,
                    stories=_editor_stories(candidates),
                )
            except Exception:
                result = None
                for alt in fallback_chain(settings):
                    try:
                        result = dedupe_stories(
                            base_url=alt["base_url"],
                            api_key=alt["api_key"],
                            model=alt["model"],
                            stories=_editor_stories(candidates),
                        )
                        break
                    except Exception:
                        result = None
                if result is None:
                    raise
            grouped = merge_editor_groups(
                candidates,
                result.get("stories") or [],
                limit=MAX_STORIES,
            )
            # A sensible editor keeps the distinct events. If it collapsed a
            # large candidate list to one or two stories, treat it as broken.
            minimum = 1 if len(selected) <= 3 else 3
            if grouped and len(grouped) >= minimum:
                new_summary = (result.get("summary") or "").strip()
                return grouped, shorten_summary(new_summary) if new_summary else summary
        except Exception:
            pass

    return collapse_story_dicts(selected, limit=MAX_STORIES), summary


def _save_digest(db: Session, dkey: date, values: dict, attempts: int = 3) -> dict:
    """Write the finished run in a short transaction.

    The run spends minutes on feeds and model calls. Managed Postgres closes a
    connection that stays idle inside a transaction ("idle-in-transaction
    timeout"), so the connection can be dead when the save starts. Retry on a
    fresh connection instead of losing the whole digest.
    """
    last: Exception | None = None
    session = db
    for _ in range(max(1, attempts)):
        try:
            row = session.query(Digest).filter_by(date=dkey).one_or_none()
            if row is None:
                row = Digest(date=dkey)
                session.add(row)
            for key, value in values.items():
                setattr(row, key, value)
            session.commit()
            session.refresh(row)
            return digest_to_dict(row)
        except OperationalError as e:
            last = e
            engine = session.get_bind()
            try:
                session.close()
            except Exception:
                pass
            if engine is None:
                break
            session = sessionmaker(
                bind=engine, autoflush=False, autocommit=False, future=True
            )()
        except Exception:
            raise
    raise last if last is not None else RuntimeError("could not save the digest")


def run_digest(db: Session, settings: Any, now: datetime | None = None, force: bool = False) -> dict:
    now = now or datetime.now(timezone.utc)
    dkey = day_key(now, settings.timezone)

    # End any transaction the caller left open, then read and let it go again.
    # The work below takes minutes, and no connection may sit idle that long.
    db.rollback()
    # A new run gives every model another chance.
    reset_exhausted()
    started = time.perf_counter()
    existing = db.query(Digest).filter_by(date=dkey).one_or_none()
    # A "running" row is the job's heartbeat and an "interrupted" one is a run
    # a restart killed. Neither is a finished digest, so they must not
    # short-circuit the real run.
    if existing and not force and existing.status not in RETRYABLE_STATUSES:
        done = digest_to_dict(existing)
        db.rollback()
        return done

    profile = get_or_create_profile(db)
    interests = profile.interests
    exclude = profile.exclude
    db.rollback()
    queries = build_queries(interests, exclude)
    raw = fetch_all_providers(queries, settings)
    fresh = recent_only(raw)
    if fresh:
        if len(fresh) < len(raw):
            logger.info(
                "digest %s: dropped %d older articles", dkey, len(raw) - len(fresh)
            )
        raw = fresh
    else:
        logger.warning(
            "digest %s: no recent articles found in %d; using all", dkey, len(raw)
        )
    logger.info(
        "digest %s: %d articles fetched in %.1fs",
        dkey,
        len(raw),
        time.perf_counter() - started,
    )
    deduped = dedupe_articles(raw)
    # Different outlets word the same event differently. Collapse those before
    # the cap, otherwise one event can fill the first 100 slots from one query
    # and hide every other topic. Then keep the LLM input bounded.
    items = cap_articles(collapse_articles(deduped), settings.max_articles)

    status = "ok"
    summary = ""
    selected: list[dict] = []
    error = None
    model_used = settings.llm_model

    try:
        result = summarize_articles_batched(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            interests=interests,
            exclude=exclude,
            articles=[a.to_dict() for a in items],
            fallbacks=fallback_chain(settings),
        )
        logger.info(
            "digest %s: model pass on %d articles in %.1fs",
            dkey,
            len(items),
            time.perf_counter() - started,
        )
        summary = (result.get("summary") or "").strip()
        candidates = _merge_relevance(
            items, result.get("relevant") or [], limit=None
        )
        selected, summary = finalize_stories(
            candidates, settings=settings, summary=summary
        )
        logger.info(
            "digest %s: %d stories ready in %.1fs",
            dkey,
            len(selected),
            time.perf_counter() - started,
        )
    except Exception as e:
        status = "error"
        error = str(e)
        # fallback: keep raw (undecorated) list so the day's record isn't lost
        summary = "AI summarization failed. Showing unfiltered articles."
        fallback = [a.to_dict() for a in items]
        selected = collapse_story_dicts(fallback, limit=MAX_STORIES)

    return _save_digest(
        db,
        dkey,
        {
            "status": status,
            "summary": summary,
            "articles": selected,
            "raw_count": len(deduped),
            "selected_count": len(selected),
            "model_used": model_used,
            "error": error,
            # created_at doubles as "when this run started", so a later re-run
            # must not inherit the first attempt's timestamp.
            "created_at": now,
        },
    )


# A background run that is killed by a deploy or restart leaves a "running"
# placeholder behind. It must not look like an active run forever.
RUN_STALE_AFTER_SECONDS = 30 * 60
RETRYABLE_STATUSES = {"running", "interrupted"}
INTERRUPTED_MESSAGE = "The previous run was interrupted before it finished. Click Run now to retry."
INTERRUPTED_ERROR = "the server restarted before the run finished"


def mark_running_as_interrupted(db: Session) -> int:
    """A fresh process has no in-flight job, so any "running" row is stale."""
    rows = db.query(Digest).filter(Digest.status == "running").all()
    for row in rows:
        row.status = "interrupted"
        row.summary = INTERRUPTED_MESSAGE
        row.error = row.error or INTERRUPTED_ERROR
        row.articles = []
        row.raw_count = 0
        row.selected_count = 0
    if rows:
        db.commit()
    return len(rows)


def digest_to_dict(row: Digest) -> dict:
    status = row.status
    created_at = row.created_at
    if status == "running" and created_at is not None:
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - created_at).total_seconds()
        if age > RUN_STALE_AFTER_SECONDS:
            status = "interrupted"
    return {
        "date": row.date.isoformat(),
        "status": status,
        "summary": row.summary,
        "articles": row.articles or [],
        "raw_count": row.raw_count,
        "selected_count": row.selected_count,
        "error": row.error,
        "created_at": created_at.isoformat() if created_at else None,
    }
