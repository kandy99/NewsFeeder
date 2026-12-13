"""The digest run must not die when the database drops an idle connection."""

from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.models import Digest, Profile
from app.providers.base import Article
from app.digest import _save_digest, run_digest


def make_session():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        future=True,
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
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


def dead_connection_error():
    return OperationalError(
        "UPDATE digests SET status=%(status)s",
        {},
        Exception("terminating connection due to idle-in-transaction timeout"),
    )


def test_save_retries_on_a_new_connection(monkeypatch):
    db = make_session()
    real_commit = db.commit
    calls = {"n": 0}

    def commit_fails_once():
        calls["n"] += 1
        if calls["n"] == 1:
            db.commit = real_commit
            raise dead_connection_error()
        return real_commit()

    monkeypatch.setattr(db, "commit", commit_fails_once)

    today = datetime(2026, 6, 10, 12, 0, tzinfo=timezone.utc).date()
    out = _save_digest(db, today, {"status": "ok", "summary": "saved later"})

    assert out["status"] == "ok"
    assert calls["n"] >= 1
    row = db.query(Digest).filter_by(date=today).one()
    assert row.summary == "saved later"


def test_no_transaction_is_held_during_network_work(monkeypatch):
    db = make_session()
    db.add(Profile(id=1, interests="AI", exclude=""))
    db.commit()
    in_tx = {}

    def fake_fetch_all(queries, settings):
        in_tx["value"] = db.in_transaction()
        return [
            Article(
                title="AI chip",
                url="https://a.com/1",
                source="S",
                published_at="2026-06-10",
                snippet="about AI",
                provider="rss",
            )
        ]

    monkeypatch.setattr("app.digest.fetch_all_providers", fake_fetch_all)
    monkeypatch.setattr(
        "app.digest.summarize_articles",
        lambda **kw: {"summary": "AI digest", "relevant": [{"id": 0, "why_relevant": "x"}]},
    )

    out = run_digest(db, S(), now=datetime(2026, 6, 10, 12, 0, tzinfo=timezone.utc))

    assert in_tx["value"] is False
    assert out["status"] == "ok"


def test_run_digest_survives_a_dropped_connection_at_save(monkeypatch):
    db = make_session()
    db.add(Profile(id=1, interests="AI", exclude=""))
    db.commit()

    monkeypatch.setattr(
        "app.digest.fetch_all_providers",
        lambda q, s: [
            Article(
                title="AI chip",
                url="https://a.com/1",
                source="S",
                published_at="2026-06-10",
                snippet="about AI",
                provider="rss",
            )
        ],
    )
    monkeypatch.setattr(
        "app.digest.summarize_articles",
        lambda **kw: {"summary": "AI digest", "relevant": [{"id": 0, "why_relevant": "x"}]},
    )

    real_commit = db.commit
    state = {"failed": False}

    def commit_dies_once():
        if not state["failed"]:
            state["failed"] = True
            db.commit = real_commit
            raise dead_connection_error()
        return real_commit()

    monkeypatch.setattr(db, "commit", commit_dies_once)

    out = run_digest(db, S(), now=datetime(2026, 6, 10, 12, 0, tzinfo=timezone.utc))

    assert out["status"] == "ok"
    assert out["summary"] == "AI digest"
    assert state["failed"] is True
