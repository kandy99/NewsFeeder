from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "sqlite+pysqlite:///:memory:"
    app_token: str = "change-me"
    cron_secret: str = "change-me"
    timezone: str = "UTC"

    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: str = ""
    llm_model: str = "openai/gpt-oss-20b"
    # Tried in order when a model hits its quota or a size limit.
    llm_fallback_models: str = "llama-3.1-8b-instant,llama-3.3-70b-versatile"
    # Optional second provider (different base URL and key).
    llm_fallback_base_url: str = ""
    llm_fallback_api_key: str = ""
    llm_fallback_model: str = ""

    newsapi_key: str = ""
    gnews_key: str = ""

    max_articles: int = 100


def get_settings() -> Settings:
    return Settings()
