from app.providers.rss import parse_rss_entries, build_google_news_url


SAMPLE_FEED = b"""<?xml version='1.0'?>
<rss version='2.0'><channel>
  <item>
    <title>AI chips surge - Example News</title>
    <link>https://news.example.com/ai-chips</link>
    <pubDate>Mon, 10 Jun 2026 10:00:00 GMT</pubDate>
    <description>Chip makers rally.</description>
    <source>Example News</source>
  </item>
  <item>
    <title>Another story</title>
    <link>https://news.example.com/other</link>
    <pubDate>Mon, 10 Jun 2026 09:00:00 GMT</pubDate>
    <description>Something else.</description>
  </item>
</channel></rss>
"""


def test_parse_rss_entries():
    items = parse_rss_entries(SAMPLE_FEED, provider="rss")
    assert len(items) == 2
    assert items[0].title.startswith("AI chips surge")
    assert items[0].url == "https://news.example.com/ai-chips"
    assert items[0].provider == "rss"
    assert items[0].source == "Example News"


def test_build_google_news_url():
    url = build_google_news_url("AI India")
    assert "news.google.com/rss/search" in url
    assert "q=AI+India" in url or "q=AI%20India" in url


def test_parse_rss_entries_skips_missing_title_or_link():
    feed = b"""<?xml version='1.0'?><rss version='2.0'><channel>
  <item><title></title><link>https://a.com/1</link></item>
  <item><title>No link</title></item>
  <item><title>Good</title><link>https://a.com/2</link></item>
</channel></rss>"""
    items = parse_rss_entries(feed)
    assert len(items) == 1
    assert items[0].url == "https://a.com/2"
