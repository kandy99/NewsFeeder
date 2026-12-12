# News Digest (Daily, AI-filtered) — Design

## Summary
A single-user, free, Render-hosted web app that auto-runs every day to collect news (up to ~100 articles) from multiple providers, uses a free OpenAI-compatible LLM to pick what is relevant to a saved interest profile, and stores a day-by-day digest record the user can browse.

## Goals
- Search news by keyword/topic of interest.
- Auto-run every day on a schedule and keep a searchable record by day.
- Multiple news providers: Google News RSS by default (no key); optional NewsAPI and GNews when keys are configured.
- AI filters ~100 articles down to what is relevant to the user and writes a concise digest.
- Relevance driven by a saved interest profile (plus the day’s queries).
- All components free ($0).

## Non-goals
- Multi-user auth/accounts.
- Paid services or paid tiers.
- Real-time/streaming news; this is a daily digest.
- Guaranteed “no-key” AI summarization (free LLM tiers require a free API key).

## Constraints & hosting (all free)
- **Render** free web service (Python). Sleeps when idle (first load ~30–60s wake) — acceptable for 1 user. Free filesystem is ephemeral.
- **cron-job.org** (free) triggers the daily run.
- **Neon** free Postgres stores the profile and day-by-day digests (durable across redeploys).
- **Groq** free API key as default LLM; swappable via config to Gemini (AI Studio), NVIDIA NIM, OpenRouter (:free), or any OpenAI-compatible endpoint.
- News: **Google News RSS** (no key). Optional **NewsAPI** / **GNews** (free keys).

## Architecture (Approach A)
- Single Python 3.11 **FastAPI** + **uvicorn** service.
- Serves a small static single-page UI (plain HTML/CSS/JS, no build step) and JSON API.
- All config/secrets via environment variables. `.env.example` documents them; no secrets committed.

### Proposed layout
```
news-digest/
  app/
    main.py          # FastAPI app: serves UI + API routes
    config.py        # env vars (DB, LLM, provider keys, cron/app tokens)
    db.py            # Postgres (Neon) connection/session
    models.py        # DB models (Profile, Digest)
    providers/
      base.py        # common interface + normalized Article shape
      rss.py         # Google News RSS (default, no key)
      newsapi.py     # NewsAPI (optional)
      gnews.py       # GNews (optional)
    ai.py            # OpenAI-compatible summarizer (Groq default; swappable)
    digest.py        # daily job: fetch -> dedupe -> AI filter/summarize -> store
    static/
      index.html
      app.js
      styles.css
  requirements.txt
  .env.example
  README.md
```

## Data model (Neon Postgres)
- `profile` (single row, `id=1`)
  - `interests` (text) — topics/keywords/what matters
  - `exclude` (text, nullable) — things to ignore
  - `updated_at`
- `digests` (one per day; “record by day”)
  - `date` (DATE, unique, indexed) — day key (e.g. `2026-06-10`)
  - `status` (`ok` | `error`)
  - `summary` (text) — AI-written digest
  - `articles` (JSONB) — selected relevant articles: `{title, url, source, provider, published_at, snippet, why_relevant}`
  - `raw_count`, `selected_count` (int)
  - `model_used` (text)
  - `error` (text, nullable)
  - `created_at`

Profile stored in DB for persistence across restarts.

## Daily job flow
1. cron-job.org calls `GET/POST /api/jobs/daily?token=<CRON_SECRET>` once per day (time chosen by user). `TIMEZONE` env (default `UTC`) determines the day key.
2. Auth: validate token. Compute “today” for timezone. Idempotent: if a digest for that date exists, return it unless `?force=1`.
3. Load profile; build search queries from interests/keywords.
4. **Fetch (multi-provider):** Google News RSS per query (always on) + NewsAPI/GNews if keys set. Normalize to `{title,url,source,published_at,snippet,provider}`.
5. **Dedupe & cap:** dedupe by normalized URL/title, keep up to ~`MAX_ARTICLES` (default 100), freshest first.
6. **AI filter + summarize (OpenAI-compatible):** send profile + the items (title/snippet/source/date) to the LLM with a structured prompt requesting JSON `{summary, relevant: [{title,url,why_relevant}]}`.
7. **Store** digest for that `date` (upsert) and return it.

## UI & API
### UI (single page `/`)
- Header: “Daily News Digest”, date picker (default today), “Run now”, status.
- Profile panel: Interests, Exclude, notes; Save (persisted in DB).
- Digest view for selected day: AI summary; relevant articles list (linked title, source, published time, “why relevant”); stats (scanned/selected, providers, model).
- Day-record list: past digests by date (click to view).
- Footer: enabled providers and active model (no secrets shown).

### API
- `GET /` — UI
- `GET /api/health`
- `GET /api/profile` / `PUT /api/profile` — read/update profile (protected)
- `GET /api/digests` — list day records (latest first)
- `GET /api/digests/{date}` — get one day’s digest
- `POST /api/run?date=YYYY-MM-DD` — manual run for a day (protected)
- `GET|POST /api/jobs/daily?token=<CRON_SECRET>` — cron-triggered daily run (protected)

### Access control (single-user)
- Mutating/run endpoints require `APP_TOKEN` (header or query). UI prompts once and stores in `localStorage`.
- Cron endpoint requires `CRON_SECRET`.

## Config (env vars)
- `DATABASE_URL` (required) — Neon Postgres connection string
- `APP_TOKEN` (required)
- `CRON_SECRET` (required)
- `TIMEZONE` — default `UTC` (e.g. `Asia/Kolkata`)
- `LLM_BASE_URL` — default `https://api.groq.com/openai/v1`
- `LLM_API_KEY` — free Groq key (or Gemini/NVIDIA/OpenRouter key)
- `LLM_MODEL` — default `llama-3.1-8b-instant` (swappable)
- `NEWSAPI_KEY` / `GNEWS_KEY` — optional
- `MAX_ARTICLES` — default `100`

## Error handling & safety
- Each provider isolated; one failure doesn’t fail the job (errors recorded).
- HTTP timeouts + small retry; malformed items skipped.
- Dedupe by normalized URL/title; cap at `MAX_ARTICLES`.
- LLM: timeout, 1 retry, strict JSON parse. On LLM failure, store digest with `status=error` and the raw (unfiltered) article list so the day’s record is not lost; UI shows error + fallback.
- Cron endpoint idempotent per day; `force=1` to re-run. Token-checked.
- No secrets logged or returned to client.

## Testing
- pytest unit tests: provider normalization/dedupe, profile-to-query building, date/timezone day-key logic, digest idempotency.
- AI/provider calls mocked (no real keys/network).
- Smoke tests for `/api/health` and core routes.

## Deployment (free, README)
1. Create Neon free Postgres → `DATABASE_URL`.
2. Create free Groq API key (or Gemini/NVIDIA/OpenRouter).
3. Push to GitHub; create Render free web service; set env vars; start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
4. Create cron-job.org job hitting `https://<app>.onrender.com/api/jobs/daily?token=<CRON_SECRET>` daily at chosen time.
5. Open app, set interest profile, optionally “Run now”.

## Risks / notes
- Render free sleeps (cold start). cron-job.org wake will incur it once per day.
- Free LLM tiers have rate/size limits; prompt batches items (title/snippet) to stay within context.
- RSS/NewsAPI/GNews availability/quotas vary; RSS is the no-key baseline.
- “Free” LLM still requires a free signup/key.
