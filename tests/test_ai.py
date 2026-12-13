import json
from app.ai import build_dedupe_messages, build_messages, parse_llm_json, parse_retry_after


def test_build_messages_contains_profile_and_articles():
    msgs = build_messages(
        interests="AI, cloud",
        exclude="crypto",
        articles=[{"id": 3, "title": "AI chip", "url": "https://a.com", "snippet": "s", "source": "X", "published_at": "2026-06-10"}],
    )
    assert msgs[0]["role"] == "system"
    user = msgs[1]["content"]
    assert "AI, cloud" in user
    assert "crypto" in user
    assert "AI chip" in user
    assert '"id": 3' in user


def test_build_messages_trims_long_text():
    long_snippet = "x" * 1000
    long_title = "t" * 400
    msgs = build_messages(
        interests="AI",
        exclude="",
        articles=[{"id": 0, "title": long_title, "snippet": long_snippet}],
    )
    user = msgs[1]["content"]
    assert long_snippet not in user
    assert long_snippet[:200] in user
    assert "https://" not in user


def test_selection_prompt_asks_for_one_story_per_event():
    text = build_messages(interests="AI", exclude="", articles=[])[0]["content"].lower()
    assert "same real-world event" in text
    assert "one of them" in text


def test_dedupe_messages_are_compact_and_keep_ids():
    msgs = build_dedupe_messages(
        [
            {"id": 4, "title": "AK-203 rifle handed over", "source": "A", "importance": 5, "confidence": 90},
            {"id": 5, "title": "India's new AK-203", "source": "B", "importance": 4, "confidence": 70},
        ]
    )
    assert msgs[0]["role"] == "system"
    assert "one story per event" in msgs[0]["content"].lower()
    user = msgs[1]["content"]
    assert '"id": 4' in user and '"id": 5' in user
    assert "AK-203 rifle handed over" in user


def test_parse_llm_json_plain():
    data = parse_llm_json('{"summary":"ok","relevant":[{"id":0,"why_relevant":"x"}]}')
    assert data["summary"] == "ok"
    assert data["relevant"][0]["id"] == 0


def test_parse_llm_json_fenced():
    fenced = """```json
{"summary":"hi","relevant":[]}
```"""
    data = parse_llm_json(fenced)
    assert data["summary"] == "hi"
    assert data["relevant"] == []


def test_parse_retry_after_reads_message():
    class R:
        headers = {}
        text = '{"error":{"message":"... on tokens per minute (TPM): Limit 8000, Requested 10789 ... try again in 9.6s"}}'

    wait = parse_retry_after(R())
    assert 9.0 < wait <= 65.0


def test_parse_retry_after_reads_header():
    class R:
        headers = {"retry-after": "7"}
        text = ""

    assert parse_retry_after(R()) == 7.0
