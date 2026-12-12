from app.providers.newsapi import parse_newsapi
from app.providers.gnews import parse_gnews


def test_parse_newsapi():
    payload = {
        "articles": [
            {"title": "T1", "url": "https://a.com/1", "source": {"name": "S1"}, "publishedAt": "2026-06-10T10:00:00Z", "description": "d1"},
            {"title": None, "url": "https://a.com/2"},
        ]
    }
    items = parse_newsapi(payload)
    assert len(items) == 1
    assert items[0].provider == "newsapi"
    assert items[0].source == "S1"


def test_parse_gnews():
    payload = {
        "articles": [
            {"title": "T2", "url": "https://b.com/1", "source": {"name": "S2"}, "publishedAt": "2026-06-10T10:00:00Z", "description": "d2"}
        ]
    }
    items = parse_gnews(payload)
    assert len(items) == 1
    assert items[0].provider == "gnews"
    assert items[0].url == "https://b.com/1"
