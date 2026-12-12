from datetime import date
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import Base, make_session_factory
from app.models import Profile, Digest


def make_session():
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, future=True)()


def test_profile_and_digest_roundtrip():
    db = make_session()
    p = Profile(id=1, interests="AI, cloud", exclude="crypto")
    db.add(p)
    d = Digest(
        date=date(2026, 6, 10),
        status="ok",
        summary="Today in AI...",
        articles=[{"title": "A", "url": "https://example.com/a"}],
        raw_count=10,
        selected_count=1,
        model_used="llama-3.1-8b-instant",
    )
    db.add(d)
    db.commit()

    got_p = db.get(Profile, 1)
    assert got_p.interests == "AI, cloud"
    assert got_p.exclude == "crypto"

    got_d = db.query(Digest).filter_by(date=date(2026, 6, 10)).one()
    assert got_d.status == "ok"
    assert got_d.selected_count == 1
    assert got_d.articles[0]["url"] == "https://example.com/a"


def test_session_factory_memory_sqlite_across_threads():
    import threading

    engine, SessionLocal = make_session_factory("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = SessionLocal()
    db.add(Profile(id=1, interests="x", exclude=""))
    db.commit()
    db.close()

    result = {}

    def worker():
        s = SessionLocal()
        result["interests"] = s.get(Profile, 1).interests
        s.close()

    t = threading.Thread(target=worker)
    t.start()
    t.join()
    assert result["interests"] == "x"
