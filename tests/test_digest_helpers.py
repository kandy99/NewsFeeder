from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.digest import build_queries, day_key


def test_build_queries_from_interests():
    queries = build_queries("AI, cloud computing\nIndia startups", "crypto")
    assert len(queries) >= 1
    # should include interest-derived queries
    joined = " ".join(q.lower() for q in queries)
    assert "ai" in joined
    assert "cloud" in joined or "cloud computing" in joined
    # should not be empty
    assert all(q.strip() for q in queries)


def test_build_queries_fallback():
    queries = build_queries("", "")
    assert queries == ["top news"]


def test_day_key_uses_timezone():
    # 2026-06-10 23:30:00 UTC is 2026-06-11 in Asia/Kolkata (+5:30)
    dt = datetime(2026, 6, 10, 23, 30, 0, tzinfo=timezone.utc)
    assert str(day_key(dt, "UTC")) == "2026-06-10"
    assert str(day_key(dt, "Asia/Kolkata")) == "2026-06-11"
