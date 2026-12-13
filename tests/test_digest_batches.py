from app.digest import LLM_BATCH_SIZE, summarize_articles_batched


def make_articles(n):
    return [{"title": f"T{i}", "url": f"https://a.com/{i}"} for i in range(n)]


def test_sends_articles_in_batches_and_merges(monkeypatch):
    calls = []

    def fake(**kwargs):
        calls.append(len(kwargs["articles"]))
        return {"summary": f"part{len(calls)}", "relevant": [{"id": kwargs["articles"][0]["id"]}]}

    monkeypatch.setattr("app.digest.summarize_articles", fake)
    out = summarize_articles_batched(
        base_url="u", api_key="k", model="m", interests="i", exclude="", articles=make_articles(LLM_BATCH_SIZE * 2 + 1)
    )
    assert calls == [LLM_BATCH_SIZE, LLM_BATCH_SIZE, 1]
    assert out["summary"] == "part1 part2 part3"
    assert len(out["relevant"]) == 3


def test_one_failed_batch_keeps_the_rest(monkeypatch):
    def fake(**kwargs):
        if kwargs["articles"][0]["title"] == "T10":
            raise RuntimeError("boom")
        return {"summary": "ok", "relevant": []}

    monkeypatch.setattr("app.digest.summarize_articles", fake)
    out = summarize_articles_batched(
        base_url="u", api_key="k", model="m", interests="i", exclude="", articles=make_articles(LLM_BATCH_SIZE + 1)
    )
    assert out["summary"] == "ok"


def test_all_batches_failing_raises(monkeypatch):
    def fake(**kwargs):
        raise RuntimeError("down")

    monkeypatch.setattr("app.digest.summarize_articles", fake)
    try:
        summarize_articles_batched(base_url="u", api_key="k", model="m", interests="i", exclude="", articles=make_articles(3))
    except RuntimeError as e:
        assert "down" in str(e)
    else:
        raise AssertionError("expected RuntimeError")


def test_falls_back_to_the_next_model(monkeypatch):
    seen = []

    def fake(**kwargs):
        seen.append(kwargs["model"])
        if kwargs["model"] == "main":
            raise RuntimeError("daily limit: tokens per day")
        return {"summary": "ok", "relevant": [{"id": kwargs["articles"][0]["id"]}]}

    monkeypatch.setattr("app.digest.summarize_articles", fake)
    out = summarize_articles_batched(
        base_url="u",
        api_key="k",
        model="main",
        interests="i",
        exclude="",
        articles=make_articles(2),
        fallbacks=[{"base_url": "u", "api_key": "k", "model": "backup"}],
    )
    assert seen == ["main", "backup"]
    assert out["summary"] == "ok"
    assert len(out["relevant"]) == 1
