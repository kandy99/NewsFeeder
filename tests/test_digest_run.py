from datetime import datetime, timezone, date, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import Base
from app.models import Profile, Digest
from app.digest import (
    INTERRUPTED_ERROR,
    INTERRUPTED_MESSAGE,
    RUN_STALE_AFTER_SECONDS,
    digest_to_dict,
    mark_running_as_interrupted,
    run_digest,
)


def make_session():
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, future=True)()


class S:
    timezone = "UTC"
    llm_base_url = "http://x"
    llm_api_key = "k"
    llm_model = "m"
    max_articles = 100
    newsapi_key = ""
    gnews_key = ""


def test_run_digest_stores_record(monkeypatch):
    db = make_session()
    db.add(Profile(id=1, interests="AI", exclude=""))
    db.commit()

    from app.providers.base import Article

    def fake_fetch_all(queries, settings):
        return [
            Article(title="AI chip", url="https://a.com/1", source="S", published_at="2026-06-10", snippet="about AI", provider="rss"),
            Article(title="Sports", url="https://a.com/2", source="S", published_at="2026-06-10", snippet="football", provider="rss"),
        ]

    def fake_summarize(**kwargs):
        return {"summary": "AI digest", "relevant": [{"title": "AI chip", "url": "https://a.com/1", "why_relevant": "matches AI"}]}

    monkeypatch.setattr("app.digest.fetch_all_providers", fake_fetch_all)
    monkeypatch.setattr("app.digest.summarize_articles", fake_summarize)

    result = run_digest(db, S(), now=datetime(2026, 6, 10, 12, 0, tzinfo=timezone.utc))
    assert result["date"] == "2026-06-10"
    assert result["status"] == "ok"
    assert result["selected_count"] == 1

    row = db.query(Digest).filter_by(date=date(2026, 6, 10)).one()
    assert row.summary == "AI digest"
    assert row.raw_count == 2


def test_run_digest_idempotent(monkeypatch):
    db = make_session()
    db.add(Profile(id=1, interests="AI", exclude=""))
    db.commit()

    from app.providers.base import Article

    monkeypatch.setattr(
        "app.digest.fetch_all_providers",
        lambda q, s: [Article(title="A", url="https://a.com/1", source="S", published_at="", snippet="", provider="rss")],
    )
    calls = {"n": 0}

    def fake_sum(**kwargs):
        calls["n"] += 1
        return {"summary": "s", "relevant": []}

    monkeypatch.setattr("app.digest.summarize_articles", fake_sum)

    run_digest(db, S(), now=datetime(2026, 6, 10, 12, 0, tzinfo=timezone.utc))
    run_digest(db, S(), now=datetime(2026, 6, 10, 15, 0, tzinfo=timezone.utc))
    assert calls["n"] == 1  # second call reused existing digest


def test_run_digest_replaces_a_running_heartbeat(monkeypatch):
    db = make_session()
    db.add(Profile(id=1, interests="AI", exclude=""))
    db.add(
        Digest(
            date=date(2026, 6, 10),
            status="running",
            summary="Digest is running...",
            articles=[],
        )
    )
    db.commit()

    from app.providers.base import Article

    monkeypatch.setattr(
        "app.digest.fetch_all_providers",
        lambda q, s: [
            Article(title="AI chip", url="https://a.com/1", source="S", provider="rss")
        ],
    )
    monkeypatch.setattr(
        "app.digest.summarize_articles",
        lambda **kwargs: {"summary": "done", "relevant": [{"id": 0}]},
    )

    result = run_digest(db, S(), now=datetime(2026, 6, 10, 12, 0, tzinfo=timezone.utc))

    assert result["status"] == "ok"
    assert result["summary"] == "done"
    assert result["selected_count"] == 1


def test_run_digest_collapses_same_event_before_the_llm(monkeypatch):
    db = make_session()
    db.add(Profile(id=1, interests="defence", exclude=""))
    db.commit()

    from app.providers.base import Article

    monkeypatch.setattr(
        "app.digest.fetch_all_providers",
        lambda q, s: [
            Article(
                title="Rajnath Singh gets 'SHER', India's first 100% indigenous AK-203 rifle",
                url="https://a.com/1",
                source="India Today",
                provider="rss",
            ),
            Article(
                title="India Has A New 'SHER': First 100% Indigenous AK-203 Rifle Roars From Amethi",
                url="https://b.com/2",
                source="News18",
                provider="rss",
            ),
        ],
    )
    seen = []

    def fake_sum(**kwargs):
        seen.extend(kwargs["articles"])
        return {"summary": "one event", "relevant": [{"id": 0, "importance": 5}]}

    monkeypatch.setattr("app.digest.summarize_articles", fake_sum)

    result = run_digest(db, S(), now=datetime(2026, 6, 10, 12, 0, tzinfo=timezone.utc))
    assert result["selected_count"] == 1
    assert len(seen) == 1  # the LLM only saw one article for the event
    assert result["articles"][0]["also_covered"] == 1


def test_run_digest_llm_failure_keeps_raw(monkeypatch):
    db = make_session()
    db.add(Profile(id=1, interests="AI", exclude=""))
    db.commit()

    from app.providers.base import Article

    monkeypatch.setattr(
        "app.digest.fetch_all_providers",
        lambda q, s: [Article(title="A", url="https://a.com/1", source="S", published_at="", snippet="", provider="rss")],
    )

    def boom(**kwargs):
        raise RuntimeError("llm down")

    monkeypatch.setattr("app.digest.summarize_articles", boom)

    result = run_digest(db, S(), now=datetime(2026, 6, 10, 12, 0, tzinfo=timezone.utc))
    assert result["status"] == "error"
    row = db.query(Digest).filter_by(date=date(2026, 6, 10)).one()
    assert row.status == "error"
    assert row.raw_count == 1
    assert len(row.articles) == 1  # raw fallback kept


def test_digest_to_dict_marks_a_stale_running_row_interrupted():
    db = make_session()
    old = datetime.now(timezone.utc) - timedelta(seconds=RUN_STALE_AFTER_SECONDS + 60)
    row = Digest(
        date=date(2026, 6, 10),
        status="running",
        summary="Digest is running...",
        created_at=old,
    )
    db.add(row)
    db.commit()

    body = digest_to_dict(row)

    assert body["status"] == "interrupted"
    assert body["summary"] == "Digest is running..."


def test_digest_to_dict_keeps_a_fresh_running_row():
    db = make_session()
    row = Digest(
        date=date(2026, 6, 10),
        status="running",
        summary="Digest is running...",
        created_at=datetime.now(timezone.utc),
    )
    db.add(row)
    db.commit()

    assert digest_to_dict(row)["status"] == "running"


def test_mark_running_as_interrupted_clears_the_placeholder():
    db = make_session()
    db.add(
        Digest(
            date=date(2026, 6, 10),
            status="running",
            summary="Digest is running...",
            articles=[{"title": "half-written"}],
            raw_count=3,
            selected_count=1,
        )
    )
    db.add(
        Digest(date=date(2026, 6, 9), status="ok", summary="yesterday", articles=[])
    )
    db.commit()

    assert mark_running_as_interrupted(db) == 1

    row = db.query(Digest).filter_by(date=date(2026, 6, 10)).one()
    assert row.status == "interrupted"
    assert row.summary == INTERRUPTED_MESSAGE
    assert row.error == INTERRUPTED_ERROR
    assert row.articles == []
    assert row.selected_count == 0
    # finished days are untouched
    assert db.query(Digest).filter_by(date=date(2026, 6, 9)).one().status == "ok"


def test_run_digest_retries_an_interrupted_row_without_force(monkeypatch):
    db = make_session()
    db.add(Profile(id=1, interests="AI", exclude=""))
    db.add(
        Digest(
            date=date(2026, 6, 10),
            status="interrupted",
            summary=INTERRUPTED_MESSAGE,
            error=INTERRUPTED_ERROR,
            articles=[],
        )
    )
    db.commit()

    from app.providers.base import Article

    monkeypatch.setattr(
        "app.digest.fetch_all_providers",
        lambda q, s: [
            Article(title="AI chip", url="https://a.com/1", source="S", provider="rss")
        ],
    )
    monkeypatch.setattr(
        "app.digest.summarize_articles",
        lambda **kwargs: {"summary": "fresh", "relevant": [{"id": 0}]},
    )

    result = run_digest(db, S(), now=datetime(2026, 6, 10, 12, 0, tzinfo=timezone.utc))

    assert result["status"] == "ok"
    assert result["summary"] == "fresh"
    row = db.query(Digest).filter_by(date=date(2026, 6, 10)).one()
    assert row.status == "ok"
    assert row.error is None
    assert row.created_at is not None
