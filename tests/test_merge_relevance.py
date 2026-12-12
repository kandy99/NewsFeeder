from app.providers.base import Article
from app.digest import _merge_relevance


def test_merge_by_id():
    items = [Article(title="A", url="https://a.com/1"), Article(title="B", url="https://b.com/2")]
    out = _merge_relevance(items, [{"id": 1, "why_relevant": "matches"}])
    assert len(out) == 1
    assert out[0]["url"] == "https://b.com/2"
    assert out[0]["why_relevant"] == "matches"


def test_merge_skips_unknown_and_duplicates():
    items = [Article(title="A", url="https://a.com/1")]
    out = _merge_relevance(items, [{"id": 99}, {"id": 0, "why_relevant": "x"}, {"id": 0, "why_relevant": "y"}])
    assert len(out) == 1
    assert out[0]["why_relevant"] == "x"
