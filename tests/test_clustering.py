from app.clustering import (
    clean_title,
    collapse_articles,
    collapse_story_dicts,
    event_codes,
    group_indices,
    merge_editor_groups,
)
from app.providers.base import Article


def article(title, url, source="S", snippet=""):
    return Article(title=title, url=url, source=source, snippet=snippet)


AK_TITLES = [
    ("Rajnath Singh gets 'SHER', India's first 100% indigenous AK-203 rifle", "India Today"),
    ("India Has A New 'SHER': First 100% Indigenous AK-203 Rifle Roars From UP's Amethi", "News18"),
    ("First Fully Indigenous AK-203 Rifle 'SHER' Handed Over to Rajnath Singh in Amethi", "DD India"),
]


def test_clean_title_drops_publisher_suffix():
    assert clean_title("Story headline - The Times of India") == "Story headline"


def test_event_code_reads_model_numbers_but_not_years():
    assert event_codes("India gets AK-203 rifle in 2026") == {"ak203"}
    assert event_codes("India's 2026 defence plan") == set()


def test_event_code_ignores_plain_numbers_in_prose():
    # "of 500" must not become a shared code that merges two missiles.
    assert event_codes("Army tests a missile with a range of 500 km") == set()
    assert event_codes("S-400 and J-20 deals") == {"s400", "j20"}


def test_same_event_headlines_are_grouped():
    titles = [
        "India-Malaysia 11th army-to-army staff talks in Jaipur strengthen defence cooperation.",
        "India and Malaysia Hold 11th Army-to-Army Staff Talks in Jaipur to Strengthen Defence Cooperation",
        "India, Malaysia hold 11th Army-to-Army Staff Talks to deepen defence cooperation",
        "IAF approves a 1,000-kg aerial bomb for domestic production.",
    ]
    groups = group_indices(titles)
    assert len(groups) == 2
    assert sorted(len(g) for g in groups) == [1, 3]


def test_collapse_articles_keeps_one_representative_with_coverage():
    items = [article(title, f"https://x.com/{i}", source) for i, (title, source) in enumerate(AK_TITLES)]
    items.append(article("Apple unveils a new AI chip for data centres", "https://x.com/apple", "Tech Wire"))

    out = collapse_articles(items)

    assert len(out) == 2
    ak = next(a for a in out if "AK-203" in a.title or "SHER" in a.title)
    assert ak.also_covered == 2
    assert ak.source in {"India Today", "News18", "DD India"}
    assert len(ak.also_sources) == 2
    assert ak.source not in ak.also_sources


def test_repeated_collapse_keeps_earlier_coverage():
    first = collapse_articles(
        [
            article(AK_TITLES[0][0], "https://x.com/a", "A"),
            article(AK_TITLES[1][0], "https://x.com/b", "B"),
            article(AK_TITLES[2][0], "https://x.com/c", "C"),
        ]
    )
    second = collapse_articles(first + [article("Unrelated AI chip news", "https://x.com/d", "D")])

    ak = next(a for a in second if "AK-203" in a.title or "SHER" in a.title)
    assert ak.also_covered == 2
    assert len(ak.also_sources) == 2


def test_collapse_articles_does_not_merge_different_events():
    items = [
        article(
            "PM Modi's Czech visit culminated in a strategic partnership, expanding defence cooperation.",
            "https://x.com/czech",
            "A",
        ),
        article(
            "PM Modi's visit places India in Canada's defence plans, expanding North-American cooperation.",
            "https://x.com/canada",
            "B",
        ),
    ]
    assert len(collapse_articles(items)) == 2


def test_collapse_story_dicts_merges_coverage_and_sorts():
    stories = [
        {"title": AK_TITLES[0][0], "url": "u1", "source": "A", "importance": 5, "confidence": 90},
        {"title": AK_TITLES[1][0], "url": "u2", "source": "B", "importance": 5, "confidence": 80},
        {"title": "Apple unveils a new AI chip for data centres", "url": "u3", "source": "C", "importance": 3, "confidence": 50},
    ]
    out = collapse_story_dicts(stories)

    assert len(out) == 2
    ak = next(s for s in out if "AK-203" in s["title"])
    assert ak["also_covered"] == 1
    assert ak["also_sources"] == ["B"]
    assert out[0]["importance"] == 5


def test_collapse_story_dicts_keeps_exact_title_dedupe():
    stories = [
        {"title": "Same headline", "url": "https://a.com/1", "source": "A"},
        {"title": "SAME HEADLINE!", "url": "https://b.com/2", "source": "B"},
    ]
    assert len(collapse_story_dicts(stories)) == 1


def test_merge_editor_groups_uses_ids_and_coverage():
    stories = [
        {"title": "Story A", "url": "u1", "source": "S1", "importance": 4, "confidence": 60},
        {"title": "Story A again", "url": "u2", "source": "S2", "importance": 5, "confidence": 70},
        {"title": "Story B", "url": "u3", "source": "S3", "importance": 3, "confidence": 50},
    ]
    editor = [
        {"id": 1, "duplicate_ids": [0], "why_relevant": "merged", "importance": 5, "confidence": 80},
        {"id": 2, "duplicate_ids": [99], "importance": 2, "confidence": 40},
        {"id": 99, "importance": 5},
    ]
    out = merge_editor_groups(stories, editor)

    assert [s["url"] for s in out] == ["u2", "u3"]
    assert out[0]["why_relevant"] == "merged"
    assert out[0]["also_covered"] == 1
    assert out[0]["also_sources"] == ["S1"]


def test_merge_editor_groups_ignores_an_empty_or_bad_answer():
    stories = [{"title": "Story A", "url": "u1", "source": "S1"}]
    assert merge_editor_groups(stories, []) == []
    assert merge_editor_groups(stories, [{"id": "nope"}]) == []
