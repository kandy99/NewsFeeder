"""Group articles that report the same real-world event.

Exact URL/title dedupe only removes copies. Different outlets cover the same
event with different headlines, so a digest can fill up with ten versions of
the same story. The functions here collapse those versions into one story.

The signal is deliberately cheap and deterministic:

* a shared code/name such as ``AK-203``, ``S-400`` or ``J-20``;
* at least three shared proper nouns (``Czech``, ``Republic``, ``Modi``);
* a high title similarity, for smaller rewordings.

The LLM still makes the final selection; this only stops obvious event
duplicates from flooding the candidate list and the token budget.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Sequence

from app.providers.base import Article, normalize_title

# Words that carry no event signal. Country/demonym words are removed because
# almost every story in this app mentions India.
STOPWORDS = set(
    """
    a an the and or of for to in on at by with from as is are was were be been
    being this that these those it its into over under after before amid about
    against new says say said will would can could may might not no more most
    than then also just now still yet even very much many one two three first
    second third india indian
    """.split()
)

# Capitalised title words that are not event-defining nouns.
GENERIC_CAPS = set(
    """
    the a an and or but for with from into over under after before amid about
    against video opinion analysis highlights highlight explores explore explains
    details detail reports report shows show summarises summarise update updates
    prime minister pm new first second third india indian
    defence defense security government official officials ministry
    news today top best big key major live watch
    partnership strategic strategy ties tie deal deals pact pacts agreement
    talks talk visit meeting meet summit cooperation collaboration relationship
    relations
    jan feb mar apr may jun jul aug sep oct nov dec
    """.split()
)

# Years are not event codes: every story in December 2026 mentions 2026.
YEARS = {2020, 2021, 2022, 2023, 2024, 2025, 2026, 2027, 2028, 2029, 2030}
CODE_RE = re.compile(r"([A-Za-z]{1,6})([- ]?)(\d{1,4})\b")
SOURCE_SUFFIX_RE = re.compile(r"\s+[-|]\s+[^-|]{2,60}$")
PROPER_RE = re.compile(r"\b[A-Z][A-Za-z0-9]*")

# Tuned on real Google News RSS headlines from the defence profile.
DEFAULT_THRESHOLD = 0.45
DEFAULT_PROPER_MIN = 3


def clean_title(title: str) -> str:
    """Drop the trailing " - Publisher" part before reading the headline."""
    return SOURCE_SUFFIX_RE.sub("", (title or "").strip())


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower().replace("-", " "))
    return [w for w in words if w not in STOPWORDS and len(w) > 1]


def event_codes(title: str) -> set[str]:
    """Model numbers and programme names: AK-203 -> ak203, J-20 -> j20."""
    codes: set[str] = set()
    for match in CODE_RE.finditer(clean_title(title)):
        letters, separator, digits = match.groups()
        # "range of 500 km" and "in 500 days" are prose, not model numbers.
        # A space is only accepted when the code is written in capitals.
        if separator == " " and not letters.isupper():
            continue
        if int(digits) in YEARS:
            continue
        codes.add(letters.lower() + digits)
    return codes


def proper_nouns(title: str) -> set[str]:
    """Capitalised words, minus the first word and common title words."""
    found = PROPER_RE.findall(clean_title(title))
    return {
        w.lower()
        for w in found[1:]
        # keep two-letter acronyms such as AI, US and UK
        if (len(w) > 2 or (len(w) == 2 and w.isupper()))
        and w.lower() not in GENERIC_CAPS
    }


def _tfidf(docs: Sequence[Sequence[str]]) -> list[dict[str, float]]:
    dfs: Counter[str] = Counter()
    for doc in docs:
        for token in set(doc):
            dfs[token] += 1
    n = len(docs)
    vectors: list[dict[str, float]] = []
    for doc in docs:
        tf = Counter(doc)
        vec = {
            token: (1.0 + math.log(count)) * math.log((1.0 + n) / (1.0 + dfs[token]))
            for token, count in tf.items()
        }
        norm = math.sqrt(sum(value * value for value in vec.values())) or 1.0
        vectors.append({token: value / norm for token, value in vec.items()})
    return vectors


def _cosine(a: dict[str, float], b: dict[str, float]) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(value * b.get(token, 0.0) for token, value in a.items())


def _same_event(
    i: int,
    j: int,
    vectors: list[dict[str, float]],
    codes: list[set[str]],
    proper: list[set[str]],
    threshold: float,
    proper_min: int,
) -> bool:
    if codes[i] & codes[j]:
        return True
    similarity = _cosine(vectors[i], vectors[j])
    shared_names = proper[i] & proper[j]
    # Shared names alone can merge different events about the same people, so
    # require some headline overlap as well.
    if len(shared_names) >= proper_min and similarity >= 0.15:
        return True
    # Two named entities plus a fairly similar headline is the Czech-visit case:
    # strong enough to merge, but "Modi in Czechia" vs "Modi in Canada" only
    # shares one name and stays separate.
    if len(shared_names) >= 2 and similarity >= 0.40:
        return True
    return similarity >= threshold


def group_indices(
    titles: Sequence[str],
    *,
    threshold: float = DEFAULT_THRESHOLD,
    proper_min: int = DEFAULT_PROPER_MIN,
) -> list[list[int]]:
    """Return groups of indexes whose titles describe the same event."""
    docs = [tokenize(clean_title(title)) for title in titles]
    vectors = _tfidf(docs)
    codes = [event_codes(title) for title in titles]
    proper = [proper_nouns(title) for title in titles]

    parent = list(range(len(titles)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i in range(len(titles)):
        for j in range(i + 1, len(titles)):
            if _same_event(i, j, vectors, codes, proper, threshold, proper_min):
                union(i, j)

    groups: dict[int, list[int]] = {}
    for i in range(len(titles)):
        groups.setdefault(find(i), []).append(i)
    # keep document order inside each group, and groups in first-seen order
    return sorted(groups.values(), key=lambda group: group[0])


def _unique_sources(values: Sequence[str], exclude: str = "") -> list[str]:
    seen = {exclude.strip().lower()} if exclude else set()
    out: list[str] = []
    for value in values:
        name = (value or "").strip()
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        out.append(name)
    return out


def _richness(article: Article) -> tuple[int, int, int]:
    """Pick the most useful article as the cluster's representative."""
    return (
        1 if (article.snippet or "").strip() else 0,
        len((article.title or "") + " " + (article.snippet or "")),
        1 if (article.source or "").strip() else 0,
    )


def collapse_articles(
    articles: Sequence[Article],
    *,
    threshold: float = DEFAULT_THRESHOLD,
    proper_min: int = DEFAULT_PROPER_MIN,
) -> list[Article]:
    """Merge same-event articles, keeping one representative per event."""
    if len(articles) < 2:
        return list(articles)

    groups = group_indices(
        [a.title or "" for a in articles], threshold=threshold, proper_min=proper_min
    )
    out: list[Article] = []
    for group in groups:
        members = [articles[i] for i in group]
        rep = max(members, key=_richness)
        others = [a for a in members if a is not rep]
        also_sources = _unique_sources(
            [s for s in (rep.also_sources or [])]
            + [a.source for a in others]
            + [s for a in others for s in (a.also_sources or [])],
            exclude=rep.source,
        )
        out.append(
            Article(
                title=rep.title,
                url=rep.url,
                source=rep.source,
                published_at=rep.published_at,
                snippet=rep.snippet,
                provider=rep.provider,
                also_covered=int(rep.also_covered or 0)
                + len(others)
                + sum(int(a.also_covered or 0) for a in others),
                also_sources=also_sources,
            )
        )
    return out


def collapse_story_dicts(
    stories: Sequence[dict[str, Any]],
    *,
    threshold: float = DEFAULT_THRESHOLD,
    proper_min: int = DEFAULT_PROPER_MIN,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Deduplicate already-selected story dicts by URL, title and event."""
    # first pass: exact URLs and normalized titles
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    unique: list[dict[str, Any]] = []
    for story in stories:
        url = (story.get("url") or "").strip()
        title = normalize_title(story.get("title") or "")
        if url and url in seen_urls:
            continue
        if title and title in seen_titles:
            continue
        if url:
            seen_urls.add(url)
        if title:
            seen_titles.add(title)
        unique.append(dict(story))

    if len(unique) < 2:
        return unique[:limit] if limit else unique

    groups = group_indices(
        [s.get("title") or "" for s in unique],
        threshold=threshold,
        proper_min=proper_min,
    )
    merged: list[dict[str, Any]] = []
    for group in groups:
        rep = dict(unique[group[0]])
        others = [unique[i] for i in group[1:]]
        if others:
            rep["importance"] = max(
                int(rep.get("importance") or 0),
                *(int(o.get("importance") or 0) for o in others),
            )
            rep["confidence"] = max(
                int(rep.get("confidence") or 0),
                *(int(o.get("confidence") or 0) for o in others),
            )
            rep["also_covered"] = int(rep.get("also_covered") or 0) + sum(
                1 + int(o.get("also_covered") or 0) for o in others
            )
            rep["also_sources"] = _unique_sources(
                [s for s in (rep.get("also_sources") or [])]
                + [o.get("source") or "" for o in others]
                + [s for o in others for s in (o.get("also_sources") or [])],
                exclude=rep.get("source") or "",
            )
        merged.append(rep)

    merged.sort(
        key=lambda s: (int(s.get("importance") or 0), int(s.get("confidence") or 0)),
        reverse=True,
    )
    return merged[:limit] if limit else merged


def merge_editor_groups(
    stories: Sequence[dict[str, Any]],
    editor_stories: Sequence[dict[str, Any]],
    *,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Apply the final editor's groups to the candidate story dicts.

    The editor returns one entry per event with the best ``id`` and the other
    ids for the same event. Unknown ids are ignored so a bad model answer can
    never remove every story.
    """
    out: list[dict[str, Any]] = []
    used_representatives: set[int] = set()
    for entry in editor_stories or []:
        rep_id = entry.get("id")
        if not isinstance(rep_id, int) or not (0 <= rep_id < len(stories)):
            continue
        if rep_id in used_representatives:
            continue
        used_representatives.add(rep_id)
        rep = dict(stories[rep_id])

        duplicate_ids: list[int] = []
        for value in entry.get("duplicate_ids") or []:
            if isinstance(value, int) and 0 <= value < len(stories) and value != rep_id:
                duplicate_ids.append(value)
        duplicates = [stories[i] for i in dict.fromkeys(duplicate_ids)]

        why = (entry.get("why_relevant") or "").strip()
        if why:
            rep["why_relevant"] = why
        for key, low, high in (("importance", 1, 5), ("confidence", 0, 100)):
            if entry.get(key) is not None:
                try:
                    rep[key] = max(low, min(high, int(round(float(entry[key])))))
                except (TypeError, ValueError):
                    pass

        if duplicates:
            rep["also_covered"] = int(rep.get("also_covered") or 0) + sum(
                1 + int(d.get("also_covered") or 0) for d in duplicates
            )
            rep["also_sources"] = _unique_sources(
                [s for s in (rep.get("also_sources") or [])]
                + [d.get("source") or "" for d in duplicates]
                + [s for d in duplicates for s in (d.get("also_sources") or [])],
                exclude=rep.get("source") or "",
            )
        out.append(rep)

    if not out:
        return []
    out.sort(
        key=lambda s: (int(s.get("importance") or 0), int(s.get("confidence") or 0)),
        reverse=True,
    )
    return out[:limit] if limit else out
