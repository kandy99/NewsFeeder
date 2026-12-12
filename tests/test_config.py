from app.config import Settings


def test_settings_defaults(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("APP_TOKEN", "app")
    monkeypatch.setenv("CRON_SECRET", "cron")
    # clear optional LLM/provider vars to assert defaults
    for k in ["LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY", "NEWSAPI_KEY", "GNEWS_KEY", "MAX_ARTICLES", "TIMEZONE"]:
        monkeypatch.delenv(k, raising=False)
    s = Settings(_env_file=None)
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
