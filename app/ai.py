from __future__ import annotations
import json
import re
import threading
import time
import httpx
from typing import Any

SYSTEM_PROMPT = """You are a personal news editor. Given a user's interest profile and a list of news articles, pick only the articles that are relevant to the profile and write a concise daily digest.
Return STRICT JSON only (no markdown) with this shape:
{"summary": "<short overview>", "relevant": [{"id": <article id number>, "why_relevant": "<one short sentence>", "importance": <1-5>, "confidence": <0-100>}]}
Rules:
- The summary is an overview of at most 3 short sentences. Never list every story in it; the stories are shown as a list beside it.
- Be selective: include only clearly relevant items, at most 12 in total. A long list is a failure.
- why_relevant: one short sentence of 25 words or less that says why the story matters to the profile.
- importance: a whole number from 1 to 5. 5 = one of the two biggest stories of the day; 4 = important; 3 = useful; 2 = small; 1 = barely worth reading. Do not give 5 to many stories.
- confidence: a whole number from 0 to 100. How sure you are that the story is relevant to the profile and that the facts in the title and snippet are correct. Use the full range; do not answer 100 every time.
- Several articles may describe the SAME real-world event. Return only ONE of them: the most informative article. Never return two entries for the same event. Pick the clearest headline, not the longest one.
- List the relevant stories from the most important to the least important.
- At most two stories may have importance 5. If more look like big news, use 4 for the rest.
- published_at is the date of each article. This is a daily digest: use today's news. Skip anything older than two days, however important it looks.
- If nothing is relevant, return an empty relevant list and a short summary saying so.
- Use only ids from the provided list. Do not invent articles or ids.
- Keep it factual and concise."""

DEDUPE_PROMPT = """You are the final editor of a personal daily news digest. The candidate list may contain several articles about the same real-world event, often from different outlets. Merge them.
Return STRICT JSON only (no markdown) with this shape:
{"summary": "<short overview>", "stories": [{"id": <best article id>, "duplicate_ids": [<other ids for the same event>], "why_relevant": "<one short sentence>", "importance": <1-5>, "confidence": <0-100>}]}
Rules:
- One story per event. Group every candidate about the same event under one entry and list all of its other ids in duplicate_ids. Never return two entries for the same event.
- For each event, id must be the most informative article: the clearest headline, the best source and the newest date.
- Return 8 to 12 stories when that many distinct, important events exist; otherwise return every distinct event.
- Order the stories from the most important to the least important.
- summary: a thematic overview of at most 3 short sentences. Do not list every story.
- importance: 1-5. At most two stories may be 5.
- confidence: 0-100, calibrated. Do not answer 100 every time.
- why_relevant: one short sentence of 25 words or less.
- Use only ids from the candidate list. Do not invent articles or ids.
- Keep it factual and concise."""

# Free LLM tiers cap tokens per minute. Keep the prompt small.
MAX_SNIPPET = 200
MAX_TITLE = 160


def build_messages(interests: str, exclude: str, articles: list[dict]) -> list[dict[str, str]]:
    # keep prompt compact: only the fields the model needs, with short ids instead of long URLs
    compact = [
        {
            "id": a.get("id", i),
            "title": (a.get("title") or "")[:MAX_TITLE],
            "source": (a.get("source") or "")[:60],
            "published_at": a.get("published_at") or "",
            "snippet": (a.get("snippet") or "")[:MAX_SNIPPET],
        }
        for i, a in enumerate(articles)
    ]
    user = (
        f"USER INTEREST PROFILE:\n{interests or '(none)'}\n\n"
        f"EXCLUDE / NOT INTERESTED:\n{exclude or '(none)'}\n\n"
        f"ARTICLES (JSON):\n{json.dumps(compact, ensure_ascii=False)}\n\n"
        "Select the relevant articles and return the STRICT JSON response."
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def build_dedupe_messages(stories: list[dict]) -> list[dict[str, str]]:
    """Compact prompt for the final one-story-per-event pass."""
    compact = [
        {
            "id": s.get("id", i),
            "title": (s.get("title") or "")[:MAX_TITLE],
            "source": (s.get("source") or "")[:60],
            "published_at": (s.get("published_at") or "")[:22],
            "importance": s.get("importance"),
            "confidence": s.get("confidence"),
        }
        for i, s in enumerate(stories)
    ]
    user = (
        "CANDIDATE STORIES (JSON):\n"
        f"{json.dumps(compact, ensure_ascii=False)}\n\n"
        "Group the candidates by event, keep the best article per event, and return the STRICT JSON response."
    )
    return [
        {"role": "system", "content": DEDUPE_PROMPT},
        {"role": "user", "content": user},
    ]


def parse_llm_json(text: str) -> dict[str, Any]:
    t = text.strip()
    # strip fenced code block if present
    if t.startswith("```"):
        lines = t.splitlines()
        # drop first line (``` or ```json) and last ```
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        t = "\n".join(lines).strip()
    return json.loads(t)


# A model that says "out of quota" now will say it again for every batch.
# Remember it for the rest of the run, so one dead model costs one call, not ten.
_EXHAUSTED: set[tuple[str, str]] = set()
_EXHAUSTED_LOCK = threading.Lock()


class ModelExhausted(RuntimeError):
    """This model will not answer again in this run: quota or request size."""


def reset_exhausted() -> None:
    with _EXHAUSTED_LOCK:
        _EXHAUSTED.clear()


def _mark_exhausted(base_url: str, model: str) -> None:
    with _EXHAUSTED_LOCK:
        _EXHAUSTED.add((base_url, model))


def _is_exhausted(base_url: str, model: str) -> bool:
    with _EXHAUSTED_LOCK:
        return (base_url, model) in _EXHAUSTED


def parse_retry_after(resp: httpx.Response, default: float = 10.0, cap: float = 15.0) -> float:
    """Read how long the provider asks us to wait when a rate or size limit is hit."""
    header = resp.headers.get("retry-after")
    if header:
        try:
            return min(float(header), cap)
        except ValueError:
            pass
    match = re.search(r"try again in ([0-9.]+)s", resp.text or "")
    if match:
        return min(float(match.group(1)) + 1.0, cap)
    return default


def _chat_json(
    *,
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, str]],
    timeout: float = 45.0,
    max_attempts: int = 2,
) -> dict[str, Any]:
    if not api_key:
        raise ValueError("LLM_API_KEY is not configured")
    if _is_exhausted(base_url, model):
        raise RuntimeError(f"daily limit: {model} is out of quota for this run")
    url = base_url.rstrip("/") + "/chat/completions"
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.2,
    }
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    last_err: Exception | None = None
    for _ in range(max_attempts):
        try:
            resp = httpx.post(url, json=payload, headers=headers, timeout=timeout)
            if resp.status_code in (413, 429):
                body = resp.text or ""
                low = body.lower()
                # A per-day limit will not clear by waiting: let the caller try
                # the next model instead of wasting minutes on retries.
                if "per day" in low or "TPD" in body or "tokens per day" in low:
                    _mark_exhausted(base_url, model)
                    raise ModelExhausted(f"daily limit: {body[:200]}")
                # The request is too big for this model: every batch is the
                # same size, so stop asking it.
                if resp.status_code == 413 or "too large" in low or "request too large" in low:
                    _mark_exhausted(base_url, model)
                    raise ModelExhausted(f"request too large: {body[:200]}")
                # token-per-minute limit on free tiers: wait as the provider asks, then retry
                time.sleep(parse_retry_after(resp, default=5.0, cap=12.0))
                last_err = RuntimeError(f"rate limit: {body[:200]}")
                continue
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            return parse_llm_json(content)
        except Exception as e:
            # A dead model is not worth a second attempt or a wait.
            if isinstance(e, ModelExhausted):
                raise
            last_err = e
            time.sleep(2)
    raise last_err  # type: ignore[misc]


def fallback_chain(settings: Any) -> list[dict[str, str]]:
    """The extra model/provider attempts used when the main one is full."""
    chain: list[dict[str, str]] = []
    main_model = getattr(settings, "llm_model", "")
    for name in (getattr(settings, "llm_fallback_models", "") or "").split(","):
        name = name.strip()
        if name and name != main_model:
            chain.append(
                {
                    "base_url": getattr(settings, "llm_base_url", ""),
                    "api_key": getattr(settings, "llm_api_key", ""),
                    "model": name,
                }
            )
    alt_base = getattr(settings, "llm_fallback_base_url", "")
    alt_key = getattr(settings, "llm_fallback_api_key", "")
    alt_models = [m.strip() for m in (getattr(settings, "llm_fallback_model", "") or "").split(",") if m.strip()]
    if alt_base and alt_key and alt_models:
        # A second provider can itself offer more than one model, tried in order.
        for name in alt_models:
            chain.append({"base_url": alt_base, "api_key": alt_key, "model": name})
    return chain


def summarize_articles(
    *,
    base_url: str,
    api_key: str,
    model: str,
    interests: str,
    exclude: str,
    articles: list[dict],
    timeout: float = 45.0,
    max_attempts: int = 2,
) -> dict[str, Any]:
    return _chat_json(
        base_url=base_url,
        api_key=api_key,
        model=model,
        messages=build_messages(interests, exclude, articles),
        timeout=timeout,
        max_attempts=max_attempts,
    )


def dedupe_stories(
    *,
    base_url: str,
    api_key: str,
    model: str,
    stories: list[dict],
    timeout: float = 45.0,
    max_attempts: int = 2,
) -> dict[str, Any]:
    """One final LLM pass that merges stories about the same event."""
    return _chat_json(
        base_url=base_url,
        api_key=api_key,
        model=model,
        messages=build_dedupe_messages(stories),
        timeout=timeout,
        max_attempts=max_attempts,
    )
