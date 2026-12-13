from fastapi.testclient import TestClient

TOKEN = {"X-App-Token": "test-app"}


def make_client(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("APP_TOKEN", "test-app")
    monkeypatch.setenv("CRON_SECRET", "test-cron")
    monkeypatch.setenv("LLM_API_KEY", "")
    # reload settings/app with these envs
    from importlib import reload

    import app.config as cfg
    reload(cfg)
    # Do not reload app.db: the models are bound to its Base, and a reloaded
    # Base would make create_all() a no-op ("no such table: digests").
    import app.main as mainmod
    reload(mainmod)
    mainmod.jobs.release()
    return TestClient(mainmod.app)


def test_health(monkeypatch):
    client = make_client(monkeypatch)
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_index_serves_ui(monkeypatch):
    client = make_client(monkeypatch)
    r = client.get("/")
    assert r.status_code == 200
    assert "Daily News Digest" in r.text


def test_profile_is_owner_only(monkeypatch):
    client = make_client(monkeypatch)
    assert client.get("/api/profile").status_code == 401
    r = client.get("/api/profile", headers=TOKEN)
    assert r.status_code == 200
    assert "interests" in r.json()


def test_profile_update_requires_token(monkeypatch):
    client = make_client(monkeypatch)
    body = {"interests": "AI, cloud", "exclude": "crypto"}
    assert client.put("/api/profile", json=body).status_code == 401
    r = client.put("/api/profile", headers=TOKEN, json=body)
    assert r.status_code == 200
    assert client.get("/api/profile", headers=TOKEN).json()["interests"] == "AI, cloud"
    assert client.get("/api/profile", headers=TOKEN).json()["exclude"] == "crypto"


def test_digests_list_is_public(monkeypatch):
    client = make_client(monkeypatch)
    r = client.get("/api/digests")
    assert r.status_code == 200
    assert r.json() == []


def test_missing_digest_day_is_404(monkeypatch):
    client = make_client(monkeypatch)
    assert client.get("/api/digests/2020-01-01").status_code == 404
    assert client.get("/api/digests/not-a-date").status_code == 400


def test_run_requires_token(monkeypatch):
    client = make_client(monkeypatch)
    assert client.post("/api/run").status_code == 401
    assert client.post("/api/run", params={"token": "wrong"}).status_code == 401


def test_job_status_is_owner_only(monkeypatch):
    client = make_client(monkeypatch)
    assert client.get("/api/jobs/status").status_code == 401
    r = client.get("/api/jobs/status", headers=TOKEN)
    assert r.status_code == 200
    assert r.json()["running"] is False


def test_run_now_starts_a_background_job(monkeypatch):
    client = make_client(monkeypatch)
    calls = []

    def fake_run(db, settings, now=None, force=False):
        calls.append(force)
        return {"status": "ok", "error": None}

    monkeypatch.setattr("app.main.run_digest", fake_run)
    # force=1 so an existing day record cannot short-circuit the run
    r = client.post("/api/run", params={"force": 1}, headers=TOKEN)
    assert r.status_code == 200
    body = r.json()
    assert body["started"] is True
    assert body["running"] is True
    assert calls == [True]
    # TestClient finishes background tasks before returning, so the slot is free
    state = client.get("/api/jobs/status", headers=TOKEN).json()
    assert state["running"] is False
    assert state["status"] == "ok"


def test_run_now_ignores_a_running_placeholder(monkeypatch):
    client = make_client(monkeypatch)
    from datetime import datetime, timezone

    import app.main as mainmod
    from app.digest import day_key
    from app.models import Digest

    today = day_key(datetime.now(timezone.utc), "UTC")
    db = mainmod.SessionLocal()
    try:
        db.add(Digest(date=today, status="running", summary="Digest is running...", articles=[]))
        db.commit()
    finally:
        db.close()

    calls = []
    monkeypatch.setattr(
        "app.main.run_digest",
        lambda db, settings, now=None, force=False: calls.append(force)
        or {"status": "ok", "error": None},
    )

    body = client.post("/api/run", headers=TOKEN).json()
    assert body["started"] is True
    assert calls == [False]


def test_run_now_retries_an_interrupted_day(monkeypatch):
    client = make_client(monkeypatch)
    from datetime import datetime, timezone

    import app.main as mainmod
    from app.digest import INTERRUPTED_ERROR, INTERRUPTED_MESSAGE, day_key
    from app.models import Digest

    today = day_key(datetime.now(timezone.utc), "UTC")
    db = mainmod.SessionLocal()
    try:
        db.add(
            Digest(
                date=today,
                status="interrupted",
                summary=INTERRUPTED_MESSAGE,
                error=INTERRUPTED_ERROR,
                articles=[],
            )
        )
        db.commit()
    finally:
        db.close()

    calls = []
    monkeypatch.setattr(
        "app.main.run_digest",
        lambda db, settings, now=None, force=False: calls.append(force)
        or {"status": "ok", "error": None},
    )

    body = client.post("/api/run", headers=TOKEN).json()
    assert body["started"] is True
    assert calls == [False]


def test_run_now_does_not_start_twice(monkeypatch):
    client = make_client(monkeypatch)
    from app.main import jobs

    jobs.try_start("2026-06-10")
    try:
        r = client.post("/api/run", params={"force": 1}, headers=TOKEN)
        assert r.status_code == 200
        body = r.json()
        assert body["started"] is False
        assert body["running"] is True
    finally:
        jobs.release()


def test_daily_job_accepts_app_token(monkeypatch):
    client = make_client(monkeypatch)
    calls = []

    def fake_run(db, settings, now=None, force=False):
        calls.append(force)
        return {"status": "ok"}

    monkeypatch.setattr("app.main.run_digest", fake_run)
    r = client.post("/api/jobs/daily", headers=TOKEN)
    assert r.status_code == 200
    assert calls == [False]
    # the same token in the URL is what the cron service uses
    r = client.get("/api/jobs/daily", params={"token": TOKEN["X-App-Token"]})
    assert r.status_code == 200
    r = client.get("/api/jobs/daily", params={"token": "wrong"})
    assert r.status_code == 401


def test_token_with_plus_pasted_in_a_url(monkeypatch):
    client = make_client(monkeypatch)
    monkeypatch.setattr("app.main.run_digest", lambda *a, **k: {"status": "ok"})
    # "a+b=" pasted in a URL arrives as "a b="
    from app.main import token_matches
    from app.config import get_settings

    settings = get_settings()
    settings.app_token = "a+b="
    assert token_matches("a b=", settings)
    assert token_matches("a+b=", settings)
    assert not token_matches("a b", settings)
    assert not token_matches("", settings)
    assert client.get("/api/jobs/daily", params={"token": "test-app"}).status_code == 200


def test_daily_job_requires_cron_secret(monkeypatch):
    client = make_client(monkeypatch)
    r = client.get("/api/jobs/daily")
    assert r.status_code == 401
    r = client.get("/api/jobs/daily", params={"token": "wrong"})
    assert r.status_code == 401


def test_public_status_shows_the_run_without_the_error(monkeypatch):
    client = make_client(monkeypatch)
    from app import jobs

    jobs.try_start("2026-12-13")
    jobs.finish(ok=False, error="Traceback: internal path")
    try:
        r = client.get("/api/status")
        assert r.status_code == 200
        body = r.json()
        assert body["running"] is False
        assert body["status"] == "error"
        assert "error" not in body
    finally:
        jobs.release()


def test_public_status_reports_the_newest_digest(monkeypatch):
    client = make_client(monkeypatch)
    from datetime import date

    import app.main as mainmod
    from app.models import Digest

    db = mainmod.SessionLocal()
    try:
        db.add(Digest(date=date(2026, 12, 13), status="ok", raw_count=17, selected_count=9))
        db.commit()
    finally:
        db.close()

    body = client.get("/api/status").json()
    assert body["status"] == "idle"
    assert body["last_digest"]["date"] == "2026-12-13"
    assert body["last_digest"]["selected_count"] == 9
    assert body["last_digest"]["created_at"]
