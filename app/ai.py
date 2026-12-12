from __future__ import annotations
import json
import re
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
- List the relevant stories from the most important to the least important.
- If nothing is relevant, return an empty relevant list and a short summary saying so.
- Use only ids from the provided list. Do not invent articles or ids.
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


def parse_retry_after(resp: httpx.Response, default: float = 20.0, cap: float = 65.0) -> float:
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


def summarize_articles(
    *,
    base_url: str,
    api_key: str,
    model: str,
    interests: str,
    exclude: str,
    articles: list[dict],
    timeout: float = 60.0,
    max_attempts: int = 4,
) -> dict[str, Any]:
    if not api_key:
        raise ValueError("LLM_API_KEY is not configured")
    url = base_url.rstrip("/") + "/chat/completions"
    payload = {
        "model": model,
        "messages": build_messages(interests, exclude, articles),
        "temperature": 0.2,
    }
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    last_err: Exception | None = None
    for _ in range(max_attempts):
        try:
            resp = httpx.post(url, json=payload, headers=headers, timeout=timeout)
            if resp.status_code in (413, 429):
                # token-per-minute limit on free tiers: wait as the provider asks, then retry
                time.sleep(parse_retry_after(resp))
                last_err = RuntimeError(f"rate limit: {resp.text[:200]}")
                continue
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            return parse_llm_json(content)
        except Exception as e:
            last_err = e
            time.sleep(2)
    raise last_err  # type: ignore[misc]
