"""A dead feed must be retried and reported, not silently dropped."""

from datetime import datetime, timezone
from types import SimpleNamespace

import app.digest as digest
from app import jobs
from app.providers.base import Article


def _settings():
    return SimpleNamespace(
        newsapi_key="",
        gnews_key="",
        max_articles=100,
        llm_api_key="",
        llm_base_url="http://x",
        llm_model="m",
        llm_fallback_models="",
        llm_fallback_base_url="",
        llm_fallback_model="",
    )


def _article(title):
    return Article(title=title, url="https://a.com/" + title, provider="rss")


def test_failed_feed_is_retried_and_reported(monkeypatch):
    calls = {"n": 0}

    def flaky(query):
        calls["n"] += 1
        if query == "bad":
            raise RuntimeError("boom")
        return [_article("a")]

    monkeypatch.setattr(digest, "fetch_rss", flaky)
    monkeypatch.setattr(digest.time, "sleep", lambda s: None)
    jobs.try_start("2026-12-13")
    try:
        items = digest.fetch_all_providers(["good", "bad"], _settings())
        assert len(items) == 1
        report = jobs.snapshot()["feeds"]
        assert [r["query"] for r in report] == ["good", "bad"]
        assert report[0]["count"] == 1 and report[0]["error"] == ""
        assert report[1]["count"] == 0 and "boom" in report[1]["error"]
        # good once, bad twice (one retry)
        assert calls["n"] == 3
    finally:
        jobs.release()
