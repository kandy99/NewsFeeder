from app.digest import finalize_stories


class S:
    llm_base_url = "http://x"
    llm_api_key = "k"
    llm_model = "m"


def story(title, url, source="S", importance=5, confidence=90):
    return {
        "title": title,
        "url": url,
        "source": source,
        "importance": importance,
        "confidence": confidence,
        "why_relevant": "why",
    }


def test_finalize_uses_the_editor_groups(monkeypatch):
    calls = []

    def fake(**kwargs):
        calls.append(kwargs["stories"])
        return {
            "summary": "Editor overview.",
            "stories": [
                {"id": 0, "duplicate_ids": [1], "why_relevant": "the best one", "importance": 5, "confidence": 88},
                {"id": 2, "why_relevant": "other", "importance": 3, "confidence": 50},
            ],
        }

    monkeypatch.setattr("app.digest.dedupe_stories", fake)
    selected = [
        story("AK-203 rifle handed over", "u1", "A"),
        story("India's new AK-203 rifle", "u2", "B"),
        story("AI chip launched", "u3", "C", importance=3),
    ]

    out, summary = finalize_stories(selected, settings=S(), summary="Batch overview.")

    assert summary == "Editor overview."
    assert len(out) == 2
    assert out[0]["url"] == "u1"
    assert out[0]["also_covered"] == 1
    assert out[0]["also_sources"] == ["B"]
    assert len(calls) == 1


def test_finalize_falls_back_when_the_editor_fails(monkeypatch):
    def boom(**kwargs):
        raise RuntimeError("llm down")

    monkeypatch.setattr("app.digest.dedupe_stories", boom)
    selected = [
        story("Rajnath Singh gets 'SHER', India's first 100% indigenous AK-203 rifle", "u1", "A"),
        story("India Has A New 'SHER': First 100% Indigenous AK-203 Rifle", "u2", "B"),
        story("AI chip launched", "u3", "C", importance=3),
    ]

    out, summary = finalize_stories(selected, settings=S(), summary="Batch overview.")

    assert summary == "Batch overview."
    assert len(out) == 2
    assert out[0]["also_covered"] == 1


def test_finalize_leaves_a_single_story_alone(monkeypatch):
    def fail(**kwargs):
        raise AssertionError("should not call the editor for one story")

    monkeypatch.setattr("app.digest.dedupe_stories", fail)
    out, summary = finalize_stories([story("Only story", "u1")], settings=S(), summary="s")
    assert out == [story("Only story", "u1")]
    assert summary == "s"


def test_finalize_ignores_a_too_aggressive_editor_answer(monkeypatch):
    def fake(**kwargs):
        return {"summary": "too short", "stories": [{"id": 0}]}

    monkeypatch.setattr("app.digest.dedupe_stories", fake)
    headlines = [
        "Apple unveils a new chip",
        "Google opens a new office",
        "Microsoft buys a game studio",
        "Amazon launches a tablet",
        "Meta ships a new headset",
        "Tesla cuts car prices",
        "Netflix adds more subscribers",
        "Nvidia reports strong earnings",
    ]
    selected = [story(title, f"u{i}") for i, title in enumerate(headlines)]

    out, summary = finalize_stories(selected, settings=S(), summary="Batch overview.")

    # an answer that collapses 8 distinct stories to 1 is treated as broken
    assert len(out) == 8
    assert summary == "Batch overview."
