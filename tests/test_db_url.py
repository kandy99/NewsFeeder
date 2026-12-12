from app.db import normalize_database_url


def test_postgres_urls_use_psycopg3():
    assert normalize_database_url("postgres://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_database_url("postgresql://u:p@h/db?sslmode=require") == "postgresql+psycopg://u:p@h/db?sslmode=require"


def test_other_urls_untouched():
    assert normalize_database_url("sqlite+pysqlite:///./local.db") == "sqlite+pysqlite:///./local.db"
    assert normalize_database_url("postgresql+psycopg://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
