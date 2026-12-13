"""A model that is out of quota must not be asked again in the same run."""

import app.ai as ai


class _Resp:
    def __init__(self, status_code, text):
        self.status_code = status_code
        self.text = text
        self.headers = {}


def test_daily_limit_is_remembered(monkeypatch):
    ai.reset_exhausted()
    calls = {"n": 0}

    def fake_post(url, **kwargs):
        calls["n"] += 1
        return _Resp(429, '{"error": {"message": "tokens per day (TPD) limit reached"}}')

    monkeypatch.setattr(ai.httpx, "post", fake_post)
    for _ in range(3):
        try:
            ai.summarize_articles(
                base_url="https://api.groq.com/openai/v1",
                api_key="k",
                model="m",
                interests="i",
                exclude="",
                articles=[{"id": 0, "title": "t"}],
            )
        except RuntimeError:
            pass
    assert calls["n"] == 1


def test_reset_allows_the_model_again(monkeypatch):
    ai.reset_exhausted()
    calls = {"n": 0}

    def fake_post(url, **kwargs):
        calls["n"] += 1
        return _Resp(429, "tokens per day limit")

    monkeypatch.setattr(ai.httpx, "post", fake_post)
    for _ in range(2):
        try:
            ai.summarize_articles(
                base_url="u", api_key="k", model="m", interests="i", exclude="", articles=[]
            )
        except RuntimeError:
            pass
        ai.reset_exhausted()
    assert calls["n"] == 2


def test_request_too_large_is_remembered(monkeypatch):
    ai.reset_exhausted()
    calls = {"n": 0}

    def fake_post(url, **kwargs):
        calls["n"] += 1
        return _Resp(413, "Request too large for this model")

    monkeypatch.setattr(ai.httpx, "post", fake_post)
    for _ in range(2):
        try:
            ai.summarize_articles(
                base_url="u", api_key="k", model="m", interests="i", exclude="", articles=[]
            )
        except RuntimeError:
            pass
    assert calls["n"] == 1
    ai.reset_exhausted()
