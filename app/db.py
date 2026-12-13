from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker, DeclarativeBase


class Base(DeclarativeBase):
    pass


def normalize_database_url(url: str) -> str:
    """Make a plain Postgres URL use the psycopg 3 driver the app ships with."""
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def make_engine(database_url: str):
    database_url = normalize_database_url(database_url)
    kwargs = {
        "future": True,
        "pool_pre_ping": True,
        # Neon and other managed Postgres drop a connection that sits
        # idle, so never reuse one that was idle too long.
        "pool_recycle": 180,
    }
    if database_url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in database_url:
            # StaticPool does not take a checkout timeout.
            kwargs.pop("pool_recycle", None)
            kwargs["poolclass"] = StaticPool
    else:
        kwargs["pool_timeout"] = 30
    return create_engine(database_url, **kwargs)


def make_session_factory(database_url: str):
    engine = make_engine(database_url)
    return engine, sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
