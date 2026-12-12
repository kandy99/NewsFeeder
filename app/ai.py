from __future__ import annotations
import json
import httpx
from typing import Any

SYSTEM_PROMPT = """You are a personal news editor. Given a user's interest profile and a list of news articles, pick only the articles that are relevant to the profile and write a concise daily digest.
Return STRICT JSON only (no markdown) with this shape:
{"summary": "<3-8 sentence digest>", "relevant": [{"title": "...", "url": "...", "why_relevant": "<one short sentence>"}]}
Rules:
- Be selective: include only clearly relevant items.
- If nothing is relevant, return an empty relevant list and a short summary saying so.
- Do not invent articles or URLs; only use URLs from the provided list.
- Keep it factual and concise."""


def build_messages(interests: str, exclude: str, articles: list[dict]) -> list[dict[str, str]]:
    # keep prompt compact: only the fields the model needs
    compact = [
        {
            "title": a.get("title", ""),
            "url": a.get("url", ""),
            "source": a.get("source", ""),
            "published_at": a.get("published_at", ""),
            "snippet": (a.get("snippet") or "")[:300],
        }
        for a in articles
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


def summarize_articles(
    *,
    base_url: str,
    api_key: str,
    model: str,
    interests: str,
    exclude: str,
    articles: list[dict],
    timeout: float = 60.0,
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
    for _ in range(2):  # 1 retry
        try:
            resp = httpx.post(url, json=payload, headers=headers, timeout=timeout)
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            return parse_llm_json(content)
        except Exception as e:
            last_err = e
    raise last_err  # type: ignore[misc]
