"""The digest must show today's news, not a story from last month."""

from datetime import datetime, timezone

from app.providers.base import Article, published_time, recent_only
from app.providers.rss import build_google_news_url

NOW = datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)


def make(title: str, published: str) -> Article:
    return Article(title=title, url=f"https://example.com/{title}", published_at=published)


def test_rss_query_asks_for_the_last_two_days():
    url = build_google_news_url("India defence")
    assert "when%3A2d" in url


def test_rss_query_keeps_an_existing_window():
    url = build_google_news_url("India defence when:7d")
    assert "when%3A7d" in url
    assert "when%3A2d" not in url


def test_published_time_reads_rss_and_iso_dates():
    assert published_time("Sun, 13 Dec 2026 09:55:13 GMT") == datetime(
        2026, 12, 13, 9, 55, 13, tzinfo=timezone.utc
    )
    assert published_time("2026-12-13T08:00:00Z") == datetime(
        2026, 12, 13, 8, 0, tzinfo=timezone.utc
    )
    assert published_time("") is None
    assert published_time("not a date") is None


def test_old_articles_are_dropped():
    items = [
        make("today", "Sun, 13 Dec 2026 09:00:00 GMT"),
        make("yesterday", "Sat, 12 Dec 2026 20:00:00 GMT"),
        make("last month", "Sun, 15 Nov 2026 08:00:00 GMT"),
        make("last year", "Tue, 06 May 2025 07:00:00 GMT"),
    ]
    kept = recent_only(items, now=NOW)
    assert [a.title for a in kept] == ["today", "yesterday"]


def test_article_without_a_date_is_kept():
    items = [make("no date", ""), make("old", "Sun, 15 Nov 2026 08:00:00 GMT")]
    kept = recent_only(items, now=NOW)
    assert [a.title for a in kept] == ["no date"]


def test_the_window_can_be_shortened():
    items = [make("yesterday", "Sat, 12 Dec 2026 20:00:00 GMT")]
    assert recent_only(items, max_age_hours=6, now=NOW) == []
