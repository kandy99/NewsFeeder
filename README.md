# Daily News Digest (AI-filtered)

Single-user web app that auto-runs daily to fetch ~100 news articles from multiple providers, uses a free OpenAI-compatible LLM to pick what’s relevant to your saved interest profile, and stores a day-by-day digest you can browse.

**All free:** Render + cron-job.org + Neon Postgres + Groq (default) + Google News RSS.

## Features
- Multiple news providers: Google News RSS (no key, default) + optional NewsAPI / GNews.
- AI relevance + summarization via any OpenAI-compatible API (default Groq free tier; also Gemini / NVIDIA NIM / OpenRouter).
- Event-level deduplication: ten outlets covering the same story become one entry, with "Also covered by …".
- Saved interest profile (topics/keywords/exclude).
- Auto daily run (cron) + “Run now” button. Both return immediately; the page polls the job status.
- Day-by-day digest record stored in Postgres.

## How it works
1. A scheduler hits `/api/jobs/daily?token=...` once per day, or you click “Run now”.
2. The app loads your profile, fetches up to ~100 articles, and removes exact copies.
3. Same-event headlines are collapsed before the LLM sees them, so one event cannot fill the digest.
4. The LLM selects relevant items in small batches and writes a concise digest.
5. A final editor pass merges any remaining cross-batch duplicates and picks one story per event.
6. The digest is stored for that day (viewable in the UI). Merged coverage is shown under the story.

Everyone who opens the site sees the same day’s digest, with no token. The interest profile is only for the token holder, who can also change it or run the job again; a run replaces that day’s digest for everybody.

## Environment variables
See `.env.example`. Required: `DATABASE_URL`, `APP_TOKEN`, `CRON_SECRET`. The LLM defaults to Groq (`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`).

## Local run
```bash
python -m venv .venv
.venv\Scripts\activate   # Windows
pip install -r requirements.txt
copy .env.example .env   # then edit values (or use a local sqlite URL)
uvicorn app.main:app --reload --port 8000
```
Open http://localhost:8000. Enter your `APP_TOKEN` in the UI, save your profile, click “Run now”.

> For a local quick start, use sqlite: `DATABASE_URL=sqlite+pysqlite:///./local.db`

## Deploy (all free)
1. **Neon (free Postgres):** create a project, copy the connection string as `DATABASE_URL` (use the `postgresql+psycopg://...` form; keep `sslmode=require`).
2. **Groq (free LLM key):** https://console.groq.com → create an API key → set `LLM_API_KEY`. (Or use Gemini AI Studio / NVIDIA NIM / OpenRouter by changing `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`.)
3. **Render (free web service):** connect your GitHub repo, set env vars, start command:
   ```
   uvicorn app.main:app --host 0.0.0.0 --port $PORT
   ```
4. **cron-job.org (free):** create a job that calls `https://<your-app>.onrender.com/api/jobs/daily?token=<CRON_SECRET>` once per day at your preferred time. Your app token works there too.
5. Open the app, enter the app token, set your interest profile, click “Run now”.

## API
| Route | Auth | What it does |
|---|---|---|
| `GET /` | none | The single-page UI |
| `GET /api/health` | none | Health check |
| `GET /api/profile` | `X-App-Token` | Read the interest profile (owner) |
| `PUT /api/profile` | `X-App-Token` | Update the profile (owner) |
| `GET /api/digests` | none | List day records, latest first |
| `GET /api/digests/{date}` | none | One day’s digest |
| `POST /api/run?force=1` | `X-App-Token` | Start today’s digest in the background; returns at once |
| `GET /api/jobs/status` | `X-App-Token` | Whether a run is in progress, plus its last result |
| `GET /api/status` | none | Public run state, so the page can show a cron run start and finish; also the newest saved digest |
| `GET|POST /api/jobs/daily?token=...` | `CRON_SECRET` or `APP_TOKEN` | Cron-triggered run, idempotent per day |

When the main model hits its quota, the app tries `LLM_FALLBACK_MODELS` (comma separated).
Set `LLM_FALLBACK_BASE_URL`, `LLM_FALLBACK_API_KEY` and `LLM_FALLBACK_MODEL` (also comma separated)
for a second provider. A free choice is Google AI Studio, which speaks the same API:
`LLM_FALLBACK_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai` and
`LLM_FALLBACK_MODEL=gemini-3.8-flash,gemini-3.5-flash-lite`.

## Tests
```bash
python -m pytest
```

## Notes
- Render free services sleep when idle; the first request (or the cron wake) may take ~30–60s.
- Free LLM tiers require a (free) API key and have rate/size limits. The app sends articles in batches of 10, with a short id instead of the long article URL, and waits then retries when a limit is hit. A full run can take a few minutes, so it always runs in the background and the page polls `/api/jobs/status`.
- Deduplication uses deterministic event signals first (model numbers such as `AK-203`, shared proper nouns, high title similarity). A final compact LLM call groups the remaining candidates, so cross-batch duplicates are caught too. If that call fails, the deterministic pass still runs.
- Default model is `openai/gpt-oss-20b` on Groq. The older `llama-3.1-8b-instant` is no longer served.
- If the LLM fails, the day’s record is still stored with an error status and the unfiltered article list.
- A deploy or restart kills the in-process job. On startup, a leftover `running` row becomes `interrupted`; it is shown as such and the next daily or manual run retries it.
- A manual run always stores today’s (timezone-based) day key; run with `force=1` to regenerate an existing day.
- No secrets are committed; use env vars on Render.
