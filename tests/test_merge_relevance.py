from app.providers.base import Article
from app.digest import _merge_relevance


def test_merge_by_id():
    items = [Article(title="A", url="https://a.com/1"), Article(title="B", url="https://b.com/2")]
    out = _merge_relevance(items, [{"id": 1, "why_relevant": "matches"}])
    assert len(out) == 1
    assert out[0]["url"] == "https://b.com/2"
    assert out[0]["why_relevant"] == "matches"
    # a missing score gets the neutral default
    assert out[0]["importance"] == 3
    assert out[0]["confidence"] == 50


def test_merge_relevance_scores_and_sorts():
    items = [
        Article(title="Small", url="https://a.com/1", source="S", published_at="", snippet=""),
        Article(title="Big", url="https://b.com/2", source="S", published_at="", snippet=""),
    ]
    out = _merge_relevance(
        items,
        [
            {"id": 0, "importance": 2, "confidence": 40},
            {"id": 1, "importance": 5, "confidence": 90},
        ],
    )
    # most important story first
    assert [d["title"] for d in out] == ["Big", "Small"]
    assert out[0]["importance"] == 5 and out[0]["confidence"] == 90


def test_merge_relevance_clamps_bad_scores():
    items = [Article(title="A", url="https://a.com/1", source="S", published_at="", snippet="")]
    out = _merge_relevance(items, [{"id": 0, "importance": 99, "confidence": "high"}])
    assert out[0]["importance"] == 5
    assert out[0]["confidence"] == 50


def test_merge_skips_unknown_and_duplicates():
    items = [Article(title="A", url="https://a.com/1")]
    out = _merge_relevance(items, [{"id": 99}, {"id": 0, "why_relevant": "x"}, {"id": 0, "why_relevant": "y"}])
    assert len(out) == 1
    assert out[0]["why_relevant"] == "x"


def test_merge_relevance_keeps_only_the_top_twelve():
    items = [
        Article(title=f"A{i}", url=f"https://a.com/{i}", source="S", published_at="", snippet="")
        for i in range(20)
    ]
    relevant = [{"id": i, "importance": i % 5 + 1} for i in range(20)]
    out = _merge_relevance(items, relevant)
    assert len(out) == 12
    # highest importance first
    assert out[0]["importance"] >= out[-1]["importance"]
