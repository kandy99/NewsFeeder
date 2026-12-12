import json
from app.ai import build_messages, parse_llm_json


def test_build_messages_contains_profile_and_articles():
    msgs = build_messages(
        interests="AI, cloud",
        exclude="crypto",
        articles=[{"title": "AI chip", "url": "https://a.com", "snippet": "s", "source": "X", "published_at": "2026-06-10"}],
    )
    assert msgs[0]["role"] == "system"
    user = msgs[1]["content"]
    assert "AI, cloud" in user
    assert "crypto" in user
    assert "AI chip" in user
    assert "https://a.com" in user


def test_parse_llm_json_plain():
    data = parse_llm_json('{"summary":"ok","relevant":[{"title":"T","url":"https://a.com","why_relevant":"x"}]}')
    assert data["summary"] == "ok"
    assert data["relevant"][0]["url"] == "https://a.com"


def test_parse_llm_json_fenced():
    fenced = """```json
{"summary":"hi","relevant":[]}
```"""
    data = parse_llm_json(fenced)
    assert data["summary"] == "hi"
    assert data["relevant"] == []
