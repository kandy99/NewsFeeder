from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Depends, Header, HTTPException, Query, BackgroundTasks
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import jobs
from app.config import get_settings, Settings
from app.db import Base, make_engine, make_session_factory
from app.models import Digest
from app.digest import (
    _save_digest,
    day_key,
    digest_to_dict,
    get_or_create_profile,
    mark_running_as_interrupted,
    run_digest,
    RETRYABLE_STATUSES,
)

settings = get_settings()
engine, SessionLocal = make_session_factory(settings.database_url)
Base.metadata.create_all(engine)
# Background work lives in this process. A fresh process means any row still
# marked "running" belongs to a run that a deploy or restart killed.
try:
    with SessionLocal() as _startup_db:
        mark_running_as_interrupted(_startup_db)
except Exception:
    import logging

    logging.exception("could not reconcile interrupted runs")

app = FastAPI(title="News Digest")

STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def token_matches(supplied: Optional[str], settings: Settings) -> bool:
    """Compare a token. A "+" pasted in a URL arrives as a space, so try that too."""
    allowed = {settings.app_token, settings.cron_secret} - {""}
    if not supplied:
        return False
    return supplied in allowed or supplied.replace(" ", "+") in allowed


def require_app_token(
    x_app_token: Optional[str] = Header(default=None),
    token: Optional[str] = Query(default=None),
    settings: Settings = Depends(get_settings),
):
    supplied = x_app_token or token
    if not token_matches(supplied, settings):
        raise HTTPException(status_code=401, detail="unauthorized")


def require_cron_token(
    token: Optional[str] = Query(default=None),
    x_cron_token: Optional[str] = Header(default=None),
    x_app_token: Optional[str] = Header(default=None),
    settings: Settings = Depends(get_settings),
):
    supplied = x_cron_token or x_app_token or token
    if not token_matches(supplied, settings):
        raise HTTPException(status_code=401, detail="unauthorized")


class ProfileIn(BaseModel):
    interests: str = ""
    exclude: str = ""


@app.get("/api/health")
def health():
    return {"ok": True}


# Everybody reads the same digest for the day. The interest profile and every
# write (edit the profile, run the job again) need the app token.

@app.get("/api/profile")
def read_profile(_: None = Depends(require_app_token), db: Session = Depends(get_db)):
    p = get_or_create_profile(db)
    return {
        "interests": p.interests,
        "exclude": p.exclude,
        "updated_at": p.updated_at.isoformat() if p.updated_at else None,
    }


@app.put("/api/profile")
def update_profile(body: ProfileIn, _: None = Depends(require_app_token), db: Session = Depends(get_db)):
    p = get_or_create_profile(db)
    p.interests = body.interests
    p.exclude = body.exclude
    db.commit()
    db.refresh(p)
    return {
        "interests": p.interests,
        "exclude": p.exclude,
        "updated_at": p.updated_at.isoformat() if p.updated_at else None,
    }


@app.get("/api/digests")
def list_digests(db: Session = Depends(get_db)):
    rows = db.query(Digest).order_by(Digest.date.desc()).limit(90).all()
    return [digest_to_dict(r) for r in rows]


@app.get("/api/digests/{day}")
def get_digest(day: str, db: Session = Depends(get_db)):
    from datetime import date as date_type

    try:
        d = date_type.fromisoformat(day)
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid date, use YYYY-MM-DD")
    row = db.query(Digest).filter_by(date=d).one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="not found")
    return digest_to_dict(row)


def _run_digest_job(settings: Settings, now: datetime, force: bool) -> None:
    """The actual slow work, outside the HTTP request."""
    import os, threading, time, urllib.request

    # Keep Render's free tier awake while we work: a background task is not an
    # HTTP request, so without pings the instance suspends and the run dies.
    def _keepalive():
        # Ping the public URL so Render sees traffic and does not suspend us.
        url = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/") + "/api/health"
        if not url or url == "/api/health":
            url = "http://127.0.0.1:" + os.environ.get("PORT", "8000") + "/api/health"
        while True:
            try:
                urllib.request.urlopen(url, timeout=10).read()
            except Exception:
                pass
            time.sleep(45)

    ka = threading.Thread(target=_keepalive, daemon=True)
    ka.start()

    db = SessionLocal()
    # Heartbeat row so we can tell the job actually started.
    try:
        dkey = day_key(now, settings.timezone)
        row = db.query(Digest).filter_by(date=dkey).one_or_none()
        if row is None:
            row = Digest(date=dkey)
            db.add(row)
        row.status = "running"
        row.summary = "Digest is running..."
        row.articles = []
        row.raw_count = 0
        row.selected_count = 0
        row.error = None
        row.created_at = now
        db.commit()
    except Exception:
        import logging

        logging.exception("could not write heartbeat")
    import threading as _th

    result_box = {}

    def _worker():
        try:
            result_box["r"] = run_digest(db, settings, now=now, force=force)
        except Exception as e:
            result_box["e"] = e

    w = _th.Thread(target=_worker, daemon=True)
    w.start()
    w.join(timeout=540)
    dkey = day_key(now, settings.timezone)
    if w.is_alive():
        jobs.finish(ok=False, error="run timed out after 9 minutes")
        try:
            _save_digest(
                db,
                dkey,
                {
                    "status": "error",
                    "summary": "Daily run timed out.",
                    "error": "run timed out after 9 minutes",
                },
            )
        except Exception:
            import logging

            logging.exception("could not record the timeout")
        return
    if "e" in result_box:
        err = result_box["e"]
        jobs.finish(ok=False, error=str(err))
        try:
            _save_digest(
                db,
                dkey,
                {
                    "status": "error",
                    "summary": "Daily run crashed.",
                    "error": str(err)[:2000],
                },
            )
        except Exception:
            import logging

            logging.exception("could not record the crash")
        return
    result = result_box.get("r") or {}
    jobs.finish(ok=result.get("status") != "error", error=result.get("error"))
    try:
        # run_digest already committed; nothing to do here
        pass
    except Exception:
        pass
        import logging, traceback

        logging.exception("digest run failed")
        error = traceback.format_exc()[:2000]
        jobs.finish(ok=False, error=error)
        # Keep a record of the crash so the day page is not blank.
        try:
            dkey = day_key(now, settings.timezone)
            row = db.query(Digest).filter_by(date=dkey).one_or_none()
            if row is None:
                row = Digest(date=dkey)
                db.add(row)
            row.status = "error"
            row.summary = "Daily run crashed before finishing."
            row.error = error
            db.commit()
        except Exception:
            logging.exception("could not record the crash")
    finally:
        db.close()


def _start_run(
    settings: Settings,
    now: datetime,
    force: bool,
    background_tasks: BackgroundTasks,
) -> dict:
    day = day_key(now, settings.timezone)
    if not jobs.try_start(day.isoformat()):
        return {
            "ok": True,
            "started": False,
            "running": True,
            "date": day.isoformat(),
        }
    # Return at once. The browser and cron-job.org both time out on a
    # multi-minute request; they poll /api/jobs/status instead.
    background_tasks.add_task(_run_digest_job, settings, now, force)
    return {"ok": True, "started": True, "running": True, "date": day.isoformat()}


@app.post("/api/run")
def run_now(
    force: bool = Query(default=False),
    background_tasks: BackgroundTasks = None,
    _: None = Depends(require_app_token),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    now = datetime.now(timezone.utc)
    day = day_key(now, settings.timezone)
    existing = db.query(Digest).filter_by(date=day).one_or_none()
    if existing is not None and not force and existing.status not in RETRYABLE_STATUSES:
        return {
            "ok": True,
            "started": False,
            "running": False,
            "date": day.isoformat(),
            "digest": digest_to_dict(existing),
        }
    return _start_run(settings, now, force, background_tasks)


@app.get("/api/jobs/status")
def job_status(_: None = Depends(require_app_token)):
    return jobs.snapshot()


@app.get("/api/status")
def public_status(db: Session = Depends(get_db)):
    """Public run state, so every reader sees a cron run start and finish.

    The in-memory state is lost when Render restarts or sleeps, so the newest
    saved digest is sent too: it answers "did the daily run happen today?"
    after a restart. The error text stays private (it can hold a stack trace).
    """
    s = jobs.snapshot()
    row = db.query(Digest).order_by(Digest.date.desc()).first()
    last = None
    if row is not None:
        last = {
            "date": row.date.isoformat(),
            "status": row.status,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "selected_count": row.selected_count,
        }
    return {
        "running": s["running"],
        "status": s["status"],
        "started_at": s["started_at"],
        "finished_at": s["finished_at"],
        "date": s["date"],
        "feeds": s["feeds"],
        "last_digest": last,
    }


@app.api_route("/api/jobs/daily", methods=["GET", "POST"])
def run_daily(
    force: bool = Query(default=False),
    background_tasks: BackgroundTasks = None,
    _: None = Depends(require_cron_token),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    now = datetime.now(timezone.utc)
    today = day_key(now, settings.timezone)
    existing = db.query(Digest).filter_by(date=today).one_or_none()
    if existing is not None and not force and existing.status not in RETRYABLE_STATUSES:
        return {
            "ok": True,
            "started": False,
            "running": False,
            "digest": digest_to_dict(existing),
        }
    return _start_run(settings, now, force, background_tasks)


@app.get("/")
def index():
    return FileResponse(
        STATIC_DIR / "index.html",
        headers={"Cache-Control": "no-store"},
    )
