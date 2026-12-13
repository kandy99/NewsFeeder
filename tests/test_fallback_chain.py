from types import SimpleNamespace

from app.ai import fallback_chain


def make_settings(**kw):
    base = dict(
        llm_model="main",
        llm_base_url="https://groq.example/v1",
        llm_api_key="groq-key",
        llm_fallback_models="a,b",
        llm_fallback_base_url="",
        llm_fallback_api_key="",
        llm_fallback_model="",
    )
    base.update(kw)
    return SimpleNamespace(**base)


def test_chain_tries_the_main_model_then_the_groq_fallbacks():
    chain = fallback_chain(make_settings())
    assert [c["model"] for c in chain] == ["a", "b"]
    assert all(c["base_url"] == "https://groq.example/v1" for c in chain)


def test_chain_adds_every_model_of_the_second_provider_last():
    chain = fallback_chain(
        make_settings(
            llm_fallback_base_url="https://google.example/v1beta/openai",
            llm_fallback_api_key="google-key",
            llm_fallback_model="g1, g2",
        )
    )
    assert [c["model"] for c in chain] == ["a", "b", "g1", "g2"]
    assert chain[-1]["base_url"] == "https://google.example/v1beta/openai"
    assert chain[-1]["api_key"] == "google-key"


def test_chain_skips_the_second_provider_without_a_key_or_a_model():
    assert [c["model"] for c in fallback_chain(
        make_settings(llm_fallback_base_url="https://google.example/v1beta/openai", llm_fallback_model="g1")
    )] == ["a", "b"]
    assert [c["model"] for c in fallback_chain(
        make_settings(llm_fallback_base_url="https://google.example/v1beta/openai", llm_fallback_api_key="k")
    )] == ["a", "b"]
