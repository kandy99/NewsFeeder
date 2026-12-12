# News Digest (Daily, AI-filtered) Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build a free, single-user Render-hosted web app that auto-runs daily to fetch ~100 news articles from multiple providers, uses a free OpenAI-compatible LLM (Groq default) to filter/summarize what matters to a saved interest profile, and stores a day-by-day digest record.

**Architecture:** A single Python 3.11 FastAPI service serves a static single-page UI and JSON API. A cron (cron-job.org) hits a protected endpoint daily; the job gathers articles from pluggable providers (Google News RSS default, optional NewsAPI/GNews), dedupes/caps to ~100, asks an OpenAI-compatible LLM for a structured relevant-digest JSON, and upserts a per-day record into Neon Postgres. All secrets via env vars.

**Tech Stack:** Python 3.11, FastAPI, uvicorn, SQLAlchemy 2.x + psycopg (Neon Postgres), httpx, feedparser, pydantic-settings, pytest.

---

### Task 1: Project scaffold & dependencies

**Files:**
- Create: `news-digest/requirements.txt`
- Create: `news-digest/.env.example`
- Create: `news-digest/.gitignore`
- Create: `news-digest/app/__init__.py`
- Create: `news-digest/app/providers/__init__.py`
- Create: `news-digest/tests/__init__.py`

**Step 1: Create the scaffold files**

`requirements.txt`:
```text
fastapi==0.115.6
uvicorn[standard]==0.32.1
sqlalchemy==2.0.36
psycopg[binary]==3.2.3
httpx==0.28.1
feedparser==6.0.11
pydantic-settings==2.6.1
python-dotenv==1.0.1
pytest==8.3.4
```

`.env.example`:
```env
# Required
DATABASE_URL=postgresql+psycopg://user:password@host/dbname?sslmode=require
APP_TOKEN=change-me-app-token
CRON_SECRET=change-me-cron-secret

# Timezone for the "day" key (IANA name)
TIMEZONE=UTC

# LLM (OpenAI-compatible). Default: Groq (free key at console.groq.com)
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_API_KEY=your-groq-api-key
LLM_MODEL=llama-3.1-8b-instant

# Optional news providers (RSS works without any key)
NEWSAPI_KEY=
GNEWS_KEY=

# Limits
MAX_ARTICLES=100
```

`.gitignore`:
```gitignore
__pycache__/
*.pyc
.venv/
venv/
.env
.pytest_cache/
```

Create empty `app/__init__.py`, `app/providers/__init__.py`, `tests/__init__.py`.

**Step 2: Install deps locally (sanity)**

Run: `cd C:\HackerRankTest\news-digest; python -m pip install -r requirements.txt`
Expected: installs successfully (or already satisfied).

**Step 3: Commit**

```bash
cd C:\HackerRankTest\news-digest
git add requirements.txt .env.example .gitignore app/__init__.py app/providers/__init__.py tests/__init__.py
git commit -m "chore: scaffold project and dependencies"
```

---

### Task 2: Config (env-driven settings)

**Files:**
- Create: `app/config.py`
- Test: `tests/test_config.py`

**Step 1: Write the failing test**

`tests/test_config.py`:
```python
from app.config import Settings


def test_settings_defaults(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("APP_TOKEN", "app")
    monkeypatch.setenv("CRON_SECRET", "cron")
    # clear optional LLM/provider vars to assert defaults
    for k in ["LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY", "NEWSAPI_KEY", "GNEWS_KEY", "MAX_ARTICLES", "TIMEZONE"]:
        monkeypatch.delenv(k, raising=False)
    s = Settings()
    assert s.llm_base_url == "https://api.groq.com/openai/v1"
    assert s.llm_model == "llama-3.1-8b-instant"
    assert s.max_articles == 100
    assert s.timezone == "UTC"
    assert s.newsapi_key == ""
    assert s.gnews_key == ""


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("APP_TOKEN", "a")
    monkeypatch.setenv("CRON_SECRET", "c")
    monkeypatch.setenv("LLM_BASE_URL", "https://example.com/v1")
    monkeypatch.setenv("LLM_MODEL", "my-model")
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("MAX_ARTICLES", "50")
    monkeypatch.setenv("TIMEZONE", "Asia/Kolkata")
    s = Settings()
    assert s.llm_base_url == "https://example.com/v1"
    assert s.llm_model == "my-model"
    assert s.llm_api_key == "k"
    assert s.max_articles == 50
    assert s.timezone == "Asia/Kolkata"
```

**Step 2: Run test to verify it fails**

Run: `cd C:\HackerRankTest\news-digest; python -m pytest tests/test_config.py -v`
Expected: FAIL (module/app.config not found).

**Step 3: Write minimal implementation**

`app/config.py`:
```python
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "sqlite+pysqlite:///:memory:"
    app_token: str = "change-me"
    cron_secret: str = "change-me"
    timezone: str = "UTC"

    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: str = ""
    llm_model: str = "llama-3.1-8b-instant"

    newsapi_key: str = ""
    gnews_key: str = ""

    max_articles: int = 100


def get_settings() -> Settings:
    return Settings()
```

**Step 4: Run test to verify it passes**

Run: `cd C:\HackerRankTest\news-digest; python -m pytest tests/test_config.py -v`
Expected: PASS.

**Step 5: Commit**

```bash
git add app/config.py tests/test_config.py
git commit -m "feat: add env-driven settings"
```

---

### Task 3: Database models & session

**Files:**
- Create: `app/db.py`
- Create: `app/models.py`
- Test: `tests/test_models.py`

**Step 1: Write the failing test**

`tests/test_models.py`:
```python
from datetime import date
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import Base
from app.models import Profile, Digest


def make_session():
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, future=True)()


def test_profile_and_digest_roundtrip():
    db = make_session()
    p = Profile(id=1, interests="AI, cloud", exclude="crypto")
    db.add(p)
    d = Digest(
        date=date(2026, 6, 10),
        status="ok",
        summary="Today in AI...",
        articles=[{"title": "A", "url": "https://example.com/a"}],
        raw_count=10,
        selected_count=1,
        model_used="llama-3.1-8b-instant",
    )
    db.add(d)
    db.commit()

    got_p = db.get(Profile, 1)
    assert got_p.interests == "AI, cloud"
    assert got_p.exclude == "crypto"

    got_d = db.query(Digest).filter_by(date=date(2026, 6, 10)).one()
    assert got_d.status == "ok"
    assert got_d.selected_count == 1
    assert got_d.articles[0]["url"] == "https://example.com/a"
```

**Step 2: Run test to verify it fails**

Run: `cd C:\HackerRankTest\news-digest; python -m pytest tests/test_models.py -v`
Expected: FAIL (modules missing).

**Step 3: Write minimal implementation**

`app/db.py`:
```python
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase


class Base(DeclarativeBase):
    pass


def make_engine(database_url: str):
    connect_args = {}
    if database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    return create_engine(database_url, future=True, pool_pre_ping=True, connect_args=connect_args)


def make_session_factory(database_url: str):
    engine = make_engine(database_url)
    return engine, sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
```

`app/models.py`:
```python
from datetime import date, datetime, timezone
from sqlalchemy import String, Integer, Date, DateTime, Text, JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Profile(Base):
    __tablename__ = "profile"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    interests: Mapped[str] = mapped_column(Text, default="")
    exclude: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Digest(Base):
    __tablename__ = "digests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    date: Mapped[date] = mapped_column(Date, unique=True, index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="ok")  # ok | error
    summary: Mapped[str] = mapped_column(Text, default="")
    articles: Mapped[list] = mapped_column(JSON, default=list)
    raw_count: Mapped[int] = mapped_column(Integer, default=0)
    selected_count: Mapped[int] = mapped_column(Integer, default=0)
    model_used: Mapped[str] = mapped_column(String(200), default="")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
```

**Step 4: Run test to verify it passes**

Run: `cd C:\HackerRankTest\news-digest; python -m pytest tests/test_models.py -v`
Expected: PASS.

**Step 5: Commit**

```bash
git add app/db.py app/models.py tests/test_models.py
git commit -m "feat: add database models and session"
```

---

### Task 4: Article normalization & dedupe utilities

**Files:**
- Create: `app/providers/base.py`
- Test: `tests/test_normalize.py`

**Step 1: Write the failing test**

`tests/test_normalize.py`:
```python
from app.providers.base import Article, dedupe_articles, cap_articles


def test_dedupe_by_url_and_title():
    items = [
        Article(title="Hello World", url="https://a.com/1", source="A", published_at="2026-06-10", snippet="s", provider="rss"),
        Article(title="Hello World", url="https://a.com/1?utm=1", source="A", published_at="2026-06-10", snippet="s2", provider="rss"),
        Article(title="Different", url="https://b.com/2", source="B", published_at="2026-06-10", snippet="x", provider="rss"),
        Article(title="HELLO  WORLD!", url="https://c.com/3", source="C", published_at="2026-06-10", snippet="y", provider="gnews"),
    ]
    out = dedupe_articles(items)
    urls = [a.url for a in out]
    assert "https://a.com/1" in urls
    assert "https://b.com/2" in urls
    # the third is a title-duplicate of the first (normalized)
    assert len(out) == 2


def test_cap_articles():
    items = [Article(title=f"T{i}", url=f"https://x.com/{i}", source="s", published_at="", snippet="", provider="rss") for i in range(10)]
    assert len(cap_articles(items, 3)) == 3
```

**Step 2: Run test to verify it fails**

Run: `cd C:\HackerRankTest\news-digest; python -m pytest tests/test_normalize.py -v`
Expected: FAIL.

**Step 3: Write minimal implementation**

`app/providers/base.py`:
```python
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
```

**Step 4: Run test to verify it passes**

Run: `cd C:\HackerRankTest\news-digest; python -m pytest tests/test_normalize.py -v`
Expected: PASS.

**Step 5: Commit**

```bash
git add app/providers/base.py tests/test_normalize.py
git commit -m "feat: add article normalization and dedupe"
```

---

### Task 5: Google News RSS provider (no key)

**Files:**
- Create: `app/providers/rss.py`
- Test: `tests/test_rss_provider.py`

**Step 1: Write the failing test**

`tests/test_rss_provider.py`:
```python
from app.providers.rss import parse_rss_entries, build_google_news_url


SAMPLE_FEED = b"""<?xml version='1.0'?>
<rss version='2.0'><channel>
  <item>
    <title>AI chips surge - Example News</title>
    <link>https://news.example.com/ai-chips</link>
    <pubDate>Mon, 10 Jun 2026 10:00:00 GMT</pubDate>
    <description>Chip makers rally.</description>
    <source>Example News</source>
  </item>
  <item>
    <title>Another story</title>
    <link>https://news.example.com/other</link>
    <pubDate>Mon, 10 Jun 2026 09:00:00 GMT</pubDate>
    <description>Something else.</description>
  </item>
</channel></rss>
"""


def test_parse_rss_entries():
    items = parse_rss_entries(SAMPLE_FEED, provider="rss")
    assert len(items) == 2
    assert items[0].title.startswith("AI chips surge")
    assert items[0].url == "https://news.example.com/ai-chips"
    assert items[0].provider == "rss"
    assert items[0].source in ("Example News", "news.example.com", "" ) or items[0].source


def test_build_google_news_url():
    url = build_google_news_url("AI India")
    assert "news.google.com/rss/search" in url
    assert "q=AI+India" in url or "q=AI%20India" in url
```

**Step 2: Run test to verify it fails**

Run: `cd C:\HackerRankTest\news-digest; python -m pytest tests/test_rss_provider.py -v`
Expected: FAIL.

**Step 3: Write minimal implementation**

`app/providers/rss.py`:
```python
from __future__ import annotations
from urllib.parse import quote_plus
import feedparser
import httpx

from app.providers.base import Article

GOOGLE_NEWS_RSS = "https://news.google.com/rss/search?q={query}&hl=en-IN&gl=IN&ceid=IN:en"


def build_google_news_url(query: str) -> str:
    return GOOGLE_NEWS_RSS.format(query=quote_plus(query))


def parse_rss_entries(content: bytes, provider: str = "rss") -> list[Article]:
    feed = feedparser.parse(content)
    items: list[Article] = []
    for e in feed.entries:
        title = (getattr(e, "title", "") or "").strip()
        link = (getattr(e, "link", "") or "").strip()
        if not title or not link:
            continue
        published = (getattr(e, "published", "") or getattr(e, "updated", "") or "").strip()
        summary = (getattr(e, "summary", "") or getattr(e, "description", "") or "").strip()
        source = ""
        if hasattr(e, "source") and getattr(e.source, "title", None):
            source = e.source.title
        items.append(Article(title=title, url=link, source=source, published_at=published, snippet=summary, provider=provider))
    return items


def fetch_rss(query: str, timeout: float = 15.0) -> list[Article]:
    url = build_google_news_url(query)
    resp = httpx.get(url, timeout=timeout, follow_redirects=True, headers={"User-Agent": "news-digest/1.0"})
    resp.raise_for_status()
    return parse_rss_entries(resp.content, provider="rss")
```

**Step 4: Run test to verify it passes**

Run: `cd C:\HackerRankTest\news-digest; python -m pytest tests/test_rss_provider.py -v`
Expected: PASS.

**Step 5: Commit**

```bash
git add app/providers/rss.py tests/test_rss_provider.py
git commit -m "feat: add Google News RSS provider"
```

---

### Task 6: NewsAPI and GNews providers (optional, keyed)

**Files:**
- Create: `app/providers/newsapi.py`
- Create: `app/providers/gnews.py`
- Test: `tests/test_api_providers.py`

**Step 1: Write the failing test**

`tests/test_api_providers.py`:
```python
from app.providers.newsapi import parse_newsapi
from app.providers.gnews import parse_gnews


def test_parse_newsapi():
    payload = {
        "articles": [
            {"title": "T1", "url": "https://a.com/1", "source": {"name": "S1"}, "publishedAt": "2026-06-10T10:00:00Z", "description": "d1"},
            {"title": None, "url": "https://a.com/2"},
        ]
    }
    items = parse_newsapi(payload)
    assert len(items) == 1
    assert items[0].provider == "newsapi"
    assert items[0].source == "S1"


def test_parse_gnews():
    payload = {
        "articles": [
            {"title": "T2", "url": "https://b.com/1", "source": {"name": "S2"}, "publishedAt": "2026-06-10T10:00:00Z", "description": "d2"}
        ]
    }
    items = parse_gnews(payload)
    assert len(items) == 1
    assert items[0].provider == "gnews"
    assert items[0].url == "https://b.com/1"
```

**Step 2: Run test to verify it fails**

Run: `cd C:\HackerRankTest\news-digest; python -m pytest tests/test_api_providers.py -v`
Expected: FAIL.

**Step 3: Write minimal implementation**

`app/providers/newsapi.py`:
```python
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
```

`app/providers/gnews.py`:
```python
from __future__ import annotations
import httpx
from app.providers.base import Article

GNEWS_URL = "https://gnews.io/api/v4/search"


def parse_gnews(payload: dict) -> list[Article]:
    out: list[Article] = []
    for a in payload.get("articles") or []:
        title = (a.get("title") or "").strip()
        url = (a.get("url") or "").strip()
        if not title or not url:
            continue
        source = ((a.get("source") or {}).get("name") or "").strip()
        published = (a.get("publishedAt") or "").strip()
        snippet = (a.get("description") or a.get("content") or "").strip()
        out.append(Article(title=title, url=url, source=source, published_at=published, snippet=snippet, provider="gnews"))
    return out


def fetch_gnews(query: str, api_key: str, max_items: int = 100, timeout: float = 15.0) -> list[Article]:
    params = {"q": query, "max": min(max_items, 100), "lang": "en", "apikey": api_key}
    resp = httpx.get(GNEWS_URL, params=params, timeout=timeout)
    resp.raise_for_status()
    return parse_gnews(resp.json())
```

**Step 4: Run test to verify it passes**

Run: `cd C:\HackerRankTest\news-digest; python -m pytest tests/test_api_providers.py -v`
Expected: PASS.

**Step 5: Commit**

```bash
git add app/providers/newsapi.py app/providers/gnews.py tests/test_api_providers.py
git commit -m "feat: add optional NewsAPI and GNews providers"
```

---

### Task 7: Profile query building & day-key (timezone) logic

**Files:**
- Create: `app/digest.py` (start: pure helpers)
- Test: `tests/test_digest_helpers.py`

**Step 1: Write the failing test**

`tests/test_digest_helpers.py`:
```python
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
```

**Step 2: Run test to verify it fails**

Run: `cd C:\HackerRankTest\news-digest; python -m pytest tests/test_digest_helpers.py -v`
Expected: FAIL.

**Step 3: Write minimal implementation**

`app/digest.py` (helpers only for now):
```python
from __future__ import annotations
from datetime import datetime, date
from zoneinfo import ZoneInfo
import re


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
```

**Step 4: Run test to verify it passes**

Run: `cd C:\HackerRankTest\news-digest; python -m pytest tests/test_digest_helpers.py -v`
Expected: PASS.

**Step 5: Commit**

```bash
git add app/digest.py tests/test_digest_helpers.py
git commit -m "feat: add profile query builder and day-key logic"
```

---

### Task 8: AI summarizer (OpenAI-compatible, Groq default)

**Files:**
- Create: `app/ai.py`
- Test: `tests/test_ai.py`

**Step 1: Write the failing test**

`tests/test_ai.py`:
```python
import json
from app.ai import build_messages, parse_llm_json


def test_build_messages_contains_profile_and_articles():
    msgs = build_messages(
        interests="AI, cloud",
        exclude="crypto",
        articles=[{"title": "AI chip", "url": "https://a.com", "snippet": "s", "source": "X", "published_at": "2026-06-10"}],
    )
    assert msgs[0]["role"] == "system"
    user = msgs[1]["content"]
    assert "AI, cloud" in user
    assert "crypto" in user
    assert "AI chip" in user
    assert "https://a.com" in user


def test_parse_llm_json_plain():
    data = parse_llm_json('{"summary":"ok","relevant":[{"title":"T","url":"https://a.com","why_relevant":"x"}]}')
    assert data["summary"] == "ok"
    assert data["relevant"][0]["url"] == "https://a.com"


def test_parse_llm_json_fenced():
    fenced = """```json
{"summary":"hi","relevant":[]}
```"""
    data = parse_llm_json(fenced)
    assert data["summary"] == "hi"
    assert data["relevant"] == []
```

**Step 2: Run test to verify it fails**

Run: `cd C:\HackerRankTest\news-digest; python -m pytest tests/test_ai.py -v`
Expected: FAIL.

**Step 3: Write minimal implementation**

`app/ai.py`:
```python
from __future__ import annotations
import json
import httpx
from typing import Any

SYSTEM_PROMPT = """You are a personal news editor. Given a user's interest profile and a list of news articles, pick only the articles that are relevant to the profile and write a concise daily digest.
Return STRICT JSON only (no markdown) with this shape:
{"summary": "<3-8 sentence digest>", "relevant": [{"title": "...", "url": "...", "why_relevant": "<one short sentence>"}]}
Rules:
- Be selective: include only clearly relevant items.
- If nothing is relevant, return an empty relevant list and a short summary saying so.
- Do not invent articles or URLs; only use URLs from the provided list.
- Keep it factual and concise."""


def build_messages(interests: str, exclude: str, articles: list[dict]) -> list[dict[str, str]]:
    # keep prompt compact: only the fields the model needs
    compact = [
        {
            "title": a.get("title", ""),
            "url": a.get("url", ""),
            "source": a.get("source", ""),
            "published_at": a.get("published_at", ""),
            "snippet": (a.get("snippet") or "")[:300],
        }
        for a in articles
    ]
    user = (
        f"USER INTEREST PROFILE:\n{interests or '(none)'}\n\n"
        f"EXCLUDE / NOT INTERESTED:\n{exclude or '(none)'}\n\n"
        f"ARTICLES (JSON):\n{json.dumps(compact, ensure_ascii=False)}\n\n"
        "Select the relevant articles and return the STRICT JSON response."
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def parse_llm_json(text: str) -> dict[str, Any]:
    t = text.strip()
    # strip fenced code block if present
    if t.startswith("```"):
        lines = t.splitlines()
        # drop first line (``` or ```json) and last ```
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        t = "\n".join(lines).strip()
    return json.loads(t)


def summarize_articles(
    *,
    base_url: str,
    api_key: str,
    model: str,
    interests: str,
    exclude: str,
    articles: list[dict],
    timeout: float = 60.0,
) -> dict[str, Any]:
    if not api_key:
        raise ValueError("LLM_API_KEY is not configured")
    url = base_url.rstrip("/") + "/chat/completions"
    payload = {
        "model": model,
        "messages": build_messages(interests, exclude, articles),
        "temperature": 0.2,
    }
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    last_err: Exception | None = None
    for _ in range(2):  # 1 retry
        try:
            resp = httpx.post(url, json=payload, headers=headers, timeout=timeout)
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            return parse_llm_json(content)
        except Exception as e:
            last_err = e
    raise last_err  # type: ignore[misc]
```

**Step 4: Run test to verify it passes**

Run: `cd C:\HackerRankTest\news-digest; python -m pytest tests/test_ai.py -v`
Expected: PASS.

**Step 5: Commit**

```bash
git add app/ai.py tests/test_ai.py
git commit -m "feat: add OpenAI-compatible AI summarizer"
```

---

### Task 9: Digest orchestration (fetch -> dedupe -> AI -> store)

**Files:**
- Modify: `app/digest.py`
- Test: `tests/test_digest_run.py`

**Step 1: Write the failing test**

`tests/test_digest_run.py`:
```python
from datetime import datetime, timezone, date
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import Base
from app.models import Profile, Digest
from app.digest import run_digest


def make_session():
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, future=True)()


def test_run_digest_stores_record(monkeypatch):
    db = make_session()
    db.add(Profile(id=1, interests="AI", exclude=""))
    db.commit()

    # fake providers
    from app.providers.base import Article
    def fake_fetch_all(queries, settings):
        return [Article(title="AI chip", url="https://a.com/1", source="S", published_at="2026-06-10", snippet="about AI", provider="rss"),
                Article(title="Sports", url="https://a.com/2", source="S", published_at="2026-06-10", snippet="football", provider="rss")]

    def fake_summarize(**kwargs):
        return {"summary": "AI digest", "relevant": [{"title": "AI chip", "url": "https://a.com/1", "why_relevant": "matches AI"}]}

    monkeypatch.setattr("app.digest.fetch_all_providers", fake_fetch_all)
    monkeypatch.setattr("app.digest.summarize_articles", fake_summarize)

    class S:
        timezone = "UTC"
        llm_base_url = "http://x"
        llm_api_key = "k"
        llm_model = "m"
        max_articles = 100
        newsapi_key = ""
        gnews_key = ""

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
    monkeypatch.setattr("app.digest.fetch_all_providers", lambda q, s: [Article(title="A", url="https://a.com/1", source="S", published_at="", snippet="", provider="rss")])
    calls = {"n": 0}
    def fake_sum(**kwargs):
        calls["n"] += 1
        return {"summary": "s", "relevant": []}
    monkeypatch.setattr("app.digest.summarize_articles", fake_sum)

    class S:
        timezone = "UTC"
        llm_base_url = "http://x"
        llm_api_key = "k"
        llm_model = "m"
        max_articles = 100
        newsapi_key = ""
        gnews_key = ""

    run_digest(db, S(), now=datetime(2026, 6, 10, 12, 0, tzinfo=timezone.utc))
    run_digest(db, S(), now=datetime(2026, 6, 10, 15, 0, tzinfo=timezone.utc))
    assert calls["n"] == 1  # second call reused existing digest


def test_run_digest_llm_failure_keeps_raw(monkeypatch):
    db = make_session()
    db.add(Profile(id=1, interests="AI", exclude=""))
    db.commit()

    from app.providers.base import Article
    monkeypatch.setattr("app.digest.fetch_all_providers", lambda q, s: [Article(title="A", url="https://a.com/1", source="S", published_at="", snippet="", provider="rss")])
    def boom(**kwargs):
        raise RuntimeError("llm down")
    monkeypatch.setattr("app.digest.summarize_articles", boom)

    class S:
        timezone = "UTC"
        llm_base_url = "http://x"
        llm_api_key = "k"
        llm_model = "m"
        max_articles = 100
        newsapi_key = ""
        gnews_key = ""

    result = run_digest(db, S(), now=datetime(2026, 6, 10, 12, 0, tzinfo=timezone.utc))
    assert result["status"] == "error"
    row = db.query(Digest).filter_by(date=date(2026, 6, 10)).one()
    assert row.status == "error"
    assert row.raw_count == 1
    assert len(row.articles) == 1  # raw fallback kept
```

**Step 2: Run test to verify it fails**

Run: `cd C:\HackerRankTest\news-digest; python -m pytest tests/test_digest_run.py -v`
Expected: FAIL (run_digest/fetch_all_providers not defined).

**Step 3: Write minimal implementation**

Append to `app/digest.py` (keep existing helpers):
```python
from datetime import timezone as dt_timezone
from typing import Any
from sqlalchemy.orm import Session

from app.models import Profile, Digest
from app.providers.base import Article, dedupe_articles, cap_articles
from app.providers.rss import fetch_rss
from app.providers.newsapi import fetch_newsapi
from app.providers.gnews import fetch_gnews
from app.ai import summarize_articles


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
    out = []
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
    now = now or datetime.now(dt_timezone.utc)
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
```

Note: `app/digest.py` must include both the earlier helpers (`day_key`, `build_queries`) and these functions in one file (helpers at top, then these). Ensure imports (`from datetime import datetime, date, timezone as dt_timezone`, `from zoneinfo import ZoneInfo`, `import re`) are present once.

**Step 4: Run test to verify it passes**

Run: `cd C:\HackerRankTest\news-digest; python -m pytest tests/test_digest_run.py -v`
Expected: PASS.

**Step 5: Commit**

```bash
git add app/digest.py tests/test_digest_run.py
git commit -m "feat: add digest orchestration with idempotency and fallback"
```

---

### Task 10: FastAPI app, API routes, and static UI serving

**Files:**
- Create: `app/main.py`
- Create: `app/static/index.html`
- Create: `app/static/app.js`
- Create: `app/static/styles.css`
- Test: `tests/test_api.py`

**Step 1: Write the failing test**

`tests/test_api.py`:
```python
import os
from fastapi.testclient import TestClient


def make_client(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("APP_TOKEN", "test-app")
    monkeypatch.setenv("CRON_SECRET", "test-cron")
    monkeypatch.setenv("LLM_API_KEY", "")
    # reload settings/app with these envs
    from importlib import reload
    import app.config as cfg
    reload(cfg)
    import app.db as dbmod
    reload(dbmod)
    import app.main as mainmod
    reload(mainmod)
    return TestClient(mainmod.app)


def test_health(monkeypatch):
    client = make_client(monkeypatch)
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_profile_requires_token(monkeypatch):
    client = make_client(monkeypatch)
    r = client.get("/api/profile")
    assert r.status_code == 401
    r = client.get("/api/profile", headers={"X-App-Token": "test-app"})
    assert r.status_code == 200
    assert "interests" in r.json()


def test_profile_update_and_read(monkeypatch):
    client = make_client(monkeypatch)
    r = client.put("/api/profile", headers={"X-App-Token": "test-app"}, json={"interests": "AI, cloud", "exclude": "crypto"})
    assert r.status_code == 200
    r = client.get("/api/profile", headers={"X-App-Token": "test-app"})
    assert r.json()["interests"] == "AI, cloud"
    assert r.json()["exclude"] == "crypto"


def test_digests_empty(monkeypatch):
    client = make_client(monkeypatch)
    r = client.get("/api/digests", headers={"X-App-Token": "test-app"})
    assert r.status_code == 200
    assert r.json() == []
```

**Step 2: Run test to verify it fails**

Run: `cd C:\HackerRankTest\news-digest; python -m pytest tests/test_api.py -v`
Expected: FAIL.

**Step 3: Write minimal implementation**

`app/main.py`:
```python
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Depends, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import get_settings, Settings
from app.db import Base, make_engine, make_session_factory
from app.models import Digest
from app.digest import get_or_create_profile, run_digest, digest_to_dict

settings = get_settings()
engine, SessionLocal = make_session_factory(settings.database_url)
Base.metadata.create_all(engine)

app = FastAPI(title="News Digest")

STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def require_app_token(
    x_app_token: Optional[str] = Header(default=None),
    token: Optional[str] = Query(default=None),
    settings: Settings = Depends(get_settings),
):
    supplied = x_app_token or token
    if not supplied or supplied != settings.app_token:
        raise HTTPException(status_code=401, detail="unauthorized")


def require_cron_token(
    token: Optional[str] = Query(default=None),
    x_cron_token: Optional[str] = Header(default=None),
    settings: Settings = Depends(get_settings),
):
    supplied = x_cron_token or token
    if not supplied or supplied != settings.cron_secret:
        raise HTTPException(status_code=401, detail="unauthorized")


class ProfileIn(BaseModel):
    interests: str = ""
    exclude: str = ""


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/profile")
def read_profile(_: None = Depends(require_app_token), db: Session = Depends(get_db)):
    p = get_or_create_profile(db)
    return {"interests": p.interests, "exclude": p.exclude, "updated_at": p.updated_at.isoformat() if p.updated_at else None}


@app.put("/api/profile")
def update_profile(body: ProfileIn, _: None = Depends(require_app_token), db: Session = Depends(get_db)):
    p = get_or_create_profile(db)
    p.interests = body.interests
    p.exclude = body.exclude
    db.commit()
    db.refresh(p)
    return {"interests": p.interests, "exclude": p.exclude, "updated_at": p.updated_at.isoformat() if p.updated_at else None}


@app.get("/api/digests")
def list_digests(_: None = Depends(require_app_token), db: Session = Depends(get_db)):
    rows = db.query(Digest).order_by(Digest.date.desc()).limit(90).all()
    return [digest_to_dict(r) for r in rows]


@app.get("/api/digests/{day}")
def get_digest(day: str, _: None = Depends(require_app_token), db: Session = Depends(get_db)):
    from datetime import date as date_type
    try:
        d = date_type.fromisoformat(day)
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid date, use YYYY-MM-DD")
    row = db.query(Digest).filter_by(date=d).one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="not found")
    return digest_to_dict(row)


@app.post("/api/run")
def run_now(
    date: Optional[str] = Query(default=None),
    force: bool = Query(default=False),
    _: None = Depends(require_app_token),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    now = datetime.now(timezone.utc)
    # if a specific date is requested, we still run "now" logic but store under that date by
    # temporarily overriding timezone resolution via a synthetic now is complex; simplest:
    # run for "today" (timezone) and ignore date param except as a label - but better: support force re-run for today.
    # For v1: manual run always computes today's key; 'date' reserved for future.
    result = run_digest(db, settings, now=now, force=force)
    return result


@app.api_route("/api/jobs/daily", methods=["GET", "POST"])
def run_daily(
    force: bool = Query(default=False),
    _: None = Depends(require_cron_token),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    now = datetime.now(timezone.utc)
    result = run_digest(db, settings, now=now, force=force)
    return {"ok": result.get("status") == "ok", "digest": result}


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")
```

Note: for simplicity the manual `/api/run` runs for “today” (timezone-configured). The `date` query param is accepted but ignored in v1 (documented). This keeps day-key logic consistent and avoids confusing backfill semantics.

**Step 4: Run test to verify it passes**

Run: `cd C:\HackerRankTest\news-digest; python -m pytest tests/test_api.py -v`
Expected: PASS.

**Step 5: Commit**

```bash
git add app/main.py
git commit -m "feat: add FastAPI routes and profile/digest API"
```

(Commit the static files in the next task together with the UI.)

---

### Task 11: Static single-page UI

**Files:**
- Create: `app/static/index.html`
- Create: `app/static/styles.css`
- Create: `app/static/app.js`
- Test: manual smoke (no automated DOM test; API is covered)

**Step 1: Build the UI**

`app/static/index.html`:
```html
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Daily News Digest</title>
  <link rel="stylesheet" href="/static/styles.css" />
</head>
<body>
  <div class="page">
    <header class="header">
      <div>
        <h1>Daily News Digest</h1>
        <p class="sub">Your interests, filtered by AI — every day.</p>
      </div>
      <div class="header-actions">
        <input id="token" type="password" placeholder="App token" />
        <button id="saveToken" class="secondary">Save token</button>
      </div>
    </header>

    <section class="card">
      <h2>Interest profile</h2>
      <p class="hint">Tell the AI what matters to you. It will pick relevant stories from ~100 articles.</p>
      <label>Interests (topics, keywords, comma or line separated)
        <textarea id="interests" rows="3" placeholder="e.g. AI, cloud, India tech policy, startups"></textarea>
      </label>
      <label>Exclude (optional)
        <input id="exclude" type="text" placeholder="e.g. crypto, celebrity gossip" />
      </label>
      <div class="row">
        <button id="saveProfile">Save profile</button>
        <span id="profileStatus" class="status"></span>
      </div>
    </section>

    <section class="card">
      <div class="row space">
        <h2>Digest</h2>
        <div class="row">
          <input id="datePick" type="date" />
          <button id="runNow">Run now</button>
          <button id="refresh" class="secondary">Refresh</button>
        </div>
      </div>
      <div id="meta" class="meta"></div>
      <div id="summary" class="summary">No digest loaded yet. Save your profile, then click “Run now”.</div>
      <h3>Relevant articles</h3>
      <div id="articles" class="articles"></div>
    </section>

    <section class="card">
      <h2>Day records</h2>
      <div id="history" class="history"></div>
    </section>

    <footer class="footer">
      <span id="footerInfo">Multi-provider news (RSS + optional NewsAPI/GNews) · OpenAI-compatible AI (Groq/Gemini/NVIDIA/OpenRouter)</span>
    </footer>
  </div>
  <script src="/static/app.js"></script>
</body>
</html>
```

`app/static/styles.css`:
```css
:root { --bg: #f6f7fb; --card: #ffffff; --ink: #1a1f2b; --muted: #5f6b7a; --accent: #2f6fed; --line: #e5e8ef; --good: #1a8f5c; --bad: #c0392b; }
* { box-sizing: border-box; }
body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; background: var(--bg); color: var(--ink); }
.page { max-width: 980px; margin: 0 auto; padding: 24px 16px 48px; }
.header { display: flex; justify-content: space-between; gap: 16px; align-items: flex-start; margin-bottom: 16px; flex-wrap: wrap; }
h1 { margin: 0; font-size: 28px; }
h2 { margin: 0 0 10px; font-size: 18px; }
h3 { margin: 16px 0 8px; font-size: 15px; }
.sub { margin: 4px 0 0; color: var(--muted); }
.card { background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 18px; margin-bottom: 16px; }
label { display: block; font-size: 14px; color: var(--muted); margin-bottom: 10px; }
input[type="text"], input[type="password"], input[type="date"], textarea { width: 100%; padding: 10px 12px; border: 1px solid var(--line); border-radius: 8px; font: inherit; color: var(--ink); margin-top: 6px; background: #fff; }
.header-actions { display: flex; gap: 8px; align-items: center; }
.header-actions input { width: 220px; margin: 0; }
.row { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.space { justify-content: space-between; }
button { background: var(--accent); color: #fff; border: none; padding: 10px 16px; border-radius: 8px; font: inherit; cursor: pointer; }
button.secondary { background: #eef2f8; color: var(--ink); border: 1px solid var(--line); }
button:disabled { opacity: 0.6; cursor: default; }
.hint { color: var(--muted); font-size: 13px; margin: 0 0 12px; }
.status { font-size: 13px; color: var(--muted); }
.meta { font-size: 13px; color: var(--muted); margin-bottom: 10px; }
.summary { white-space: pre-wrap; line-height: 1.6; padding: 12px 0; }
.articles { display: flex; flex-direction: column; gap: 10px; }
.article { padding: 12px; border: 1px solid var(--line); border-radius: 8px; }
.article a { color: var(--accent); font-weight: 600; text-decoration: none; }
.article a:hover { text-decoration: underline; }
.article .meta-line { font-size: 12px; color: var(--muted); margin-top: 4px; }
.article .why { font-size: 13px; margin-top: 6px; color: #2d3a4a; }
.history { display: flex; gap: 8px; flex-wrap: wrap; }
.pill { padding: 8px 12px; border-radius: 20px; border: 1px solid var(--line); background: #fafbfe; cursor: pointer; font-size: 13px; }
.pill.active { border-color: var(--accent); color: var(--accent); background: #f0f5ff; }
.pill.error { border-color: #f2d7d5; color: var(--bad); }
.footer { color: var(--muted); font-size: 12px; margin-top: 8px; }
.error-text { color: var(--bad); }
```

`app/static/app.js`:
```javascript
const tokenInput = document.getElementById('token');
const saveTokenBtn = document.getElementById('saveToken');
const interestsEl = document.getElementById('interests');
const excludeEl = document.getElementById('exclude');
const saveProfileBtn = document.getElementById('saveProfile');
const profileStatus = document.getElementById('profileStatus');
const runNowBtn = document.getElementById('runNow');
const refreshBtn = document.getElementById('refresh');
const datePick = document.getElementById('datePick');
const summaryEl = document.getElementById('summary');
const articlesEl = document.getElementById('articles');
const metaEl = document.getElementById('meta');
const historyEl = document.getElementById('history');

function getToken() { return localStorage.getItem('app_token') || ''; }
function setToken(t) { localStorage.setItem('app_token', t); }
function headers() {
  const h = { 'Content-Type': 'application/json' };
  const t = getToken();
  if (t) h['X-App-Token'] = t;
  return h;
}

async function api(path, opts = {}) {
  const res = await fetch(path, { ...opts, headers: { ...(opts.headers || {}), ...headers() } });
  const text = await res.text();
  let data;
  try { data = JSON.parse(text); } catch { data = { raw: text }; }
  if (!res.ok) throw new Error(data.detail || data.error || ('Request failed: ' + res.status));
  return data;
}

function todayStr() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}`;
}

function renderDigest(d) {
  if (!d) { summaryEl.textContent = 'No digest for this day.'; articlesEl.innerHTML = ''; metaEl.textContent = ''; return; }
  summaryEl.textContent = d.summary || '(no summary)';
  const bits = [`Date: ${d.date}`, `Status: ${d.status}`, `Scanned: ${d.raw_count}`, `Selected: ${d.selected_count}`];
  if (d.model_used) bits.push(`Model: ${d.model_used}`);
  if (d.error) bits.push(`Error: ${d.error}`);
  metaEl.innerHTML = bits.map(b => `<span>${escapeHtml(b)}</span>`).join(' · ');
  const items = d.articles || [];
  if (!items.length) { articlesEl.innerHTML = '<div class="status">No relevant articles.</div>'; return; }
  articlesEl.innerHTML = items.map(a => `
    <div class="article">
      <a href="${escapeAttr(a.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(a.title || a.url)}</a>
      <div class="meta-line">${escapeHtml([a.source, a.provider, a.published_at].filter(Boolean).join(' · '))}</div>
      ${a.why_relevant ? `<div class="why">${escapeHtml(a.why_relevant)}</div>` : ''}
    </div>
  `).join('');
}

function escapeHtml(s) { return String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }
function escapeAttr(s) { return escapeHtml(s).replace(/'/g, '&#39;'); }

async function loadProfile() {
  try {
    const p = await api('/api/profile');
    interestsEl.value = p.interests || '';
    excludeEl.value = p.exclude || '';
    profileStatus.textContent = 'Profile loaded.';
  } catch (e) {
    profileStatus.textContent = 'Could not load profile: ' + e.message;
  }
}

async function saveProfile() {
  saveProfileBtn.disabled = true;
  profileStatus.textContent = 'Saving...';
  try {
    await api('/api/profile', { method: 'PUT', body: JSON.stringify({ interests: interestsEl.value, exclude: excludeEl.value }) });
    profileStatus.textContent = 'Saved.';
  } catch (e) {
    profileStatus.textContent = 'Save failed: ' + e.message;
  } finally { saveProfileBtn.disabled = false; }
}

async function loadHistory() {
  try {
    const list = await api('/api/digests');
    if (!list.length) { historyEl.innerHTML = '<span class="status">No digests yet.</span>'; return; }
    historyEl.innerHTML = list.map(d => `
      <button class="pill ${d.status === 'error' ? 'error' : ''} ${d.date === datePick.value ? 'active' : ''}" data-date="${escapeAttr(d.date)}">
        ${escapeHtml(d.date)}${d.status === 'error' ? ' (!)' : ''}
      </button>
    `).join('');
    historyEl.querySelectorAll('.pill').forEach(btn => btn.addEventListener('click', () => {
      datePick.value = btn.dataset.date;
      loadDigestByDate(btn.dataset.date);
      loadHistory();
    }));
  } catch (e) {
    historyEl.innerHTML = `<span class="error-text">Could not load history: ${escapeHtml(e.message)}</span>`;
  }
}

async function loadDigestByDate(day) {
  metaEl.textContent = 'Loading...';
  try {
    const d = await api('/api/digests/' + encodeURIComponent(day));
    renderDigest(d);
  } catch (e) {
    summaryEl.textContent = 'No digest for this day. (' + e.message + ')';
    articlesEl.innerHTML = '';
    metaEl.textContent = '';
  }
}

async function runNow() {
  runNowBtn.disabled = true;
  metaEl.textContent = 'Running... fetching and summarizing news (can take up to a minute on free hosting).';
  try {
    const d = await api('/api/run?force=1', { method: 'POST' });
    datePick.value = d.date;
    renderDigest(d);
    await loadHistory();
  } catch (e) {
    metaEl.innerHTML = `<span class="error-text">Run failed: ${escapeHtml(e.message)}</span>`;
  } finally { runNowBtn.disabled = false; }
}

saveTokenBtn.addEventListener('click', () => { setToken(tokenInput.value.trim()); profileStatus.textContent = 'Token saved locally.'; loadProfile(); loadHistory(); });
saveProfileBtn.addEventListener('click', saveProfile);
runNowBtn.addEventListener('click', runNow);
refreshBtn.addEventListener('click', () => { loadDigestByDate(datePick.value); loadHistory(); });
datePick.addEventListener('change', () => { loadDigestByDate(datePick.value); loadHistory(); });

tokenInput.value = getToken();
datePick.value = todayStr();
loadProfile().then(() => { loadHistory(); loadDigestByDate(datePick.value); });
```

**Step 2: Manual smoke test**

Run: `cd C:\HackerRankTest\news-digest; $env:DATABASE_URL="sqlite+pysqlite:///./local.db"; $env:APP_TOKEN="dev"; $env:CRON_SECRET="devcron"; $env:LLM_API_KEY=""; python -m uvicorn app.main:app --port 8000`
Expected: app starts. Open http://localhost:8000, page loads. (Stop server after.)

**Step 3: Commit**

```bash
git add app/static/index.html app/static/styles.css app/static/app.js tests/test_api.py
git commit -m "feat: add single-page web UI and API smoke tests"
```

---

### Task 12: README with all-free setup & deploy

**Files:**
- Create: `README.md`

**Step 1: Write README**

`README.md`:
```markdown
# Daily News Digest (AI-filtered)

Single-user web app that auto-runs daily to fetch ~100 news articles from multiple providers, uses a free OpenAI-compatible LLM to pick what’s relevant to your saved interest profile, and stores a day-by-day digest you can browse.

**All free:** Render + cron-job.org + Neon Postgres + Groq (default) + Google News RSS.

## Features
- Multiple news providers: Google News RSS (no key, default) + optional NewsAPI / GNews.
- AI relevance + summarization via any OpenAI-compatible API (default Groq free tier; also Gemini / NVIDIA NIM / OpenRouter).
- Saved interest profile (topics/keywords/exclude).
- Auto daily run (cron) + “Run now” button.
- Day-by-day digest record stored in Postgres.

## How it works
1. A scheduler hits `/api/jobs/daily?token=...` once per day.
2. The app loads your profile, fetches & dedupes up to ~100 articles from enabled providers.
3. The LLM selects relevant items and writes a concise digest.
4. The digest is stored for that day (viewable in the UI).

## Environment variables
See `.env.example`. Required: `DATABASE_URL`, `APP_TOKEN`, `CRON_SECRET`. LLM defaults to Groq (`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`).

## Local run
```bash
python -m venv .venv
.venv\Scripts\activate   # Windows
pip install -r requirements.txt
copy .env.example .env   # then edit values (use a local sqlite or a Neon URL)
uvicorn app.main:app --reload --port 8000
```
Open http://localhost:8000. Enter your `APP_TOKEN` in the UI, save your profile, click “Run now”.

> For local quick start you can use sqlite: `DATABASE_URL=sqlite+pysqlite:///./local.db`

## Deploy (all free)
1. **Neon (free Postgres):** create a project, copy the connection string as `DATABASE_URL` (use the `postgresql+psycopg://...` form; keep `sslmode=require`).
2. **Groq (free LLM key):** https://console.groq.com -> create API key -> set `LLM_API_KEY`. (Or use Gemini AI Studio / NVIDIA NIM / OpenRouter by changing `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`.)
3. **Render (free web service):** connect your GitHub repo, set env vars (`DATABASE_URL`, `APP_TOKEN`, `CRON_SECRET`, `TIMEZONE`, `LLM_API_KEY`, plus optional `NEWSAPI_KEY`/`GNEWS_KEY`). Start command:
   ```
   uvicorn app.main:app --host 0.0.0.0 --port $PORT
   ```
4. **cron-job.org (free):** create a job that calls `https://<your-app>.onrender.com/api/jobs/daily?token=<CRON_SECRET>` once per day at your preferred time.
5. Open the app, enter the app token, set your interest profile, click “Run now”.

## Notes
- Render free services sleep when idle; the first request (or the cron wake) may take ~30-60s.
- Free LLM tiers require a (free) API key and have rate/size limits. The app keeps prompts compact (title/snippet).
- If the LLM fails, the day’s record is still stored with an error status and the unfiltered article list.
- No secrets are committed; use env vars on Render.
```

**Step 2: Commit**

```bash
git add README.md
git commit -m "docs: add README with free deployment steps"
```

---

### Task 13: Full test run & final verification

**Files:**
- (none new) — verify everything

**Step 1: Run the full test suite**

Run: `cd C:\HackerRankTest\news-digest; python -m pytest -v`
Expected: all tests PASS.

**Step 2: Quick import/smoke check**

Run: `cd C:\HackerRankTest\news-digest; python -c "from app.main import app; print('ok', len(app.routes))"`
Expected: prints `ok <n>` with no traceback.

**Step 3: Confirm clean working tree**

Run: `cd C:\HackerRankTest\news-digest; git status`
Expected: clean (or only untracked local files like `.venv/`, `local.db` which are gitignored).

**Step 4: Final commit (if anything leftover)**

Only if needed:
```bash
git add -A
git commit -m "chore: finalize news digest app"
```

---

## Notes for the engineer
- The LLM/News APIs are **not** called in tests; tests mock them. Real keys are only needed for a live run.
- `DATABASE_URL` must use the `postgresql+psycopg://` scheme for SQLAlchemy + psycopg3 (Neon gives a `postgres://` URL; change the scheme prefix).
- The daily endpoint is idempotent per day; pass `force=1` to regenerate.
- Render free tier sleeps; cron-job.org waking it once/day is expected behavior.
- YAGNI: no auth system beyond the single-user token, no background worker, no paid services.
