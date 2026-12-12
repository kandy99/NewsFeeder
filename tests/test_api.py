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
    # Do not reload app.db: the models are bound to its Base, and a reloaded
    # Base would make create_all() a no-op ("no such table: digests").
    import app.main as mainmod
    reload(mainmod)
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


def test_daily_job_requires_cron_secret(monkeypatch):
    client = make_client(monkeypatch)
    r = client.get("/api/jobs/daily")
    assert r.status_code == 401
    r = client.get("/api/jobs/daily", params={"token": "wrong"})
    assert r.status_code == 401
