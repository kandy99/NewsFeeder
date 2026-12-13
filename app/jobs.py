"""Tiny in-process state for a background digest run.

Render runs one web process, so a module-level lock is enough to stop the cron
job and the "Run now" button from running the digest twice at the same time.
The UI polls ``/api/jobs/status`` instead of holding a multi-minute request
open, which is what caused the browser's NetworkError.
"""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Optional


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


_lock = threading.Lock()
_state: dict = {
    "running": False,
    "started_at": None,
    "finished_at": None,
    "status": "idle",  # idle | running | ok | error
    "error": None,
    "date": None,
    # per-feed counts of the last run, so a small digest can explain itself
    "feeds": None,
}


def try_start(day: str) -> bool:
    """Claim the run slot. False means another run is already in progress."""
    with _lock:
        if _state["running"]:
            return False
        _state.update(
            running=True,
            started_at=_now(),
            finished_at=None,
            status="running",
            error=None,
            date=day,
            feeds=None,
        )
        return True


def finish(*, ok: bool, error: Optional[str] = None) -> None:
    with _lock:
        _state.update(
            running=False,
            finished_at=_now(),
            status="ok" if ok else "error",
            error=(error or None) if not ok else None,
        )


def set_feeds(report: list) -> None:
    """Keep the last run's per-feed counts for the status banner."""
    with _lock:
        _state["feeds"] = list(report or [])


def snapshot() -> dict:
    with _lock:
        return dict(_state)


def release() -> None:
    """Clear the slot without recording a result (used by tests)."""
    with _lock:
        _state.update(
            running=False,
            finished_at=_now(),
            status="idle",
            error=None,
            date=None,
            feeds=None,
        )
