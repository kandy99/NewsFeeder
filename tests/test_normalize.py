from app.providers.base import Article, dedupe_articles, cap_articles, normalize_url


def test_dedupe_by_url_and_title():
    items = [
        Article(title="Hello World", url="https://a.com/1", source="A", published_at="2026-06-10", snippet="s", provider="rss"),
        Article(title="Hello World", url="https://a.com/1?utm=1", source="A", published_at="2026-06-10", snippet="s2", provider="rss"),
        Article(title="Different", url="https://b.com/2", source="B", published_at="2026-06-10", snippet="x", provider="rss"),
        Article(title="HELLO  WORLD!", url="https://c.com/3", source="C", published_at="2026-06-10", snippet="y", provider="gnews"),
    ]
    out = dedupe_articles(items)
    urls = [a.url for a in out]
    assert "https://a.com/1" in urls
    assert "https://b.com/2" in urls
    # the third is a title-duplicate of the first (normalized)
    assert len(out) == 2


def test_cap_articles():
    items = [Article(title=f"T{i}", url=f"https://x.com/{i}", source="s", published_at="", snippet="", provider="rss") for i in range(10)]
    assert len(cap_articles(items, 3)) == 3


def test_normalize_url_strips_tracking_and_blanks():
    assert normalize_url("https://A.com/1/?utm_source=x&fbclid=z#frag") == "https://a.com/1"
    assert normalize_url("") == ""
    assert normalize_url("   ") == ""
