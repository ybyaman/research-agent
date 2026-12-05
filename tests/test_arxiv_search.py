import sys
import types
from datetime import datetime

import pytest

from graph.state import Source, merge_sources
from tools import search

ARXIV_ENTRIES = [
    {
        "id": "http://arxiv.org/abs/2005.11401v4",
        "title": "  Retrieval-Augmented Generation\n  for Knowledge-Intensive NLP Tasks ",
        "summary": "We explore a general-purpose fine-tuning recipe for RAG models.",
        "year": 2020,
        "authors": ["Patrick Lewis", "Ethan Perez"],
    },
    {
        "id": "2312.10997v1",
        "title": "Retrieval-Augmented Generation for Large Language Models: A Survey",
        "summary": "A comprehensive survey of RAG paradigms.",
        "year": 2023,
        "authors": ["Yunfan Gao"],
    },
]


def test_arxiv_search_returns_normalized_abs_sources(monkeypatch):
    calls: list[tuple] = []

    def fake(query, k):
        calls.append((query, k))
        return ARXIV_ENTRIES

    monkeypatch.setattr(search, "_arxiv_search", fake)
    out = search.arxiv_search("  RAG   evaluation ", "r1q2", k=3)

    assert calls == [("RAG evaluation", 6)]
    assert [s.url for s in out] == [
        "https://arxiv.org/abs/2005.11401",
        "https://arxiv.org/abs/2312.10997",
    ]
    assert all(s.kind == "arxiv" and s.sub_question_id == "r1q2" for s in out)
    assert out[0].title == "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks"
    assert out[0].snippet.startswith("2020 · Patrick Lewis vd. We explore")
    assert "vd.." not in out[0].snippet
    assert out[1].snippet.startswith("2023 · Yunfan Gao. A comprehensive")


def test_arxiv_search_deduplicates_with_semantic_scholar_in_merge_sources(monkeypatch):
    monkeypatch.setattr(search, "_arxiv_search", lambda q, k: ARXIV_ENTRIES[:1])
    arxiv_sources = search.arxiv_search("rag", "r1q1", k=2)
    s2_sources = [
        Source(
            url="https://arxiv.org/abs/2005.11401",
            title="RAG Paper (S2)",
            snippet="S2 abstract",
            kind="semantic_scholar",
            sub_question_id="r1q1",
        )
    ]

    merged = merge_sources(s2_sources, arxiv_sources)
    assert len(merged) == 1
    assert merged[0].url == "https://arxiv.org/abs/2005.11401"


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("2005.11401v4", "https://arxiv.org/abs/2005.11401"),
        ("http://arxiv.org/abs/2005.11401v1", "https://arxiv.org/abs/2005.11401"),
        ("https://arxiv.org/pdf/2005.11401v2.pdf", "https://arxiv.org/abs/2005.11401"),
        ("hep-th/9901001v1", "https://arxiv.org/abs/hep-th/9901001"),
        ("", ""),
    ],
)
def test_arxiv_abs_url_normalization(raw, expected):
    assert search._arxiv_abs_url(raw) == expected


def test_arxiv_search_filters_invalid_dedupes_versions_and_caps_k(monkeypatch):
    entries = [
        "bozuk kayıt",
        {"id": "", "title": "Kimliksiz"},
        {"id": "2005.11401v1", "title": ""},
        {"id": "2005.11401v1", "title": "İlk versiyon", "summary": "x " * 400},
        {"id": "2005.11401v2", "title": "İkinci versiyon (tekrar)", "summary": "tekrar"},
        {"id": "2301.00001v1", "title": "İkinci makale", "summary": "özet"},
        {"id": "2301.00002v1", "title": "Üçüncü makale (fazla)", "summary": "özet"},
    ]
    monkeypatch.setattr(search, "_arxiv_search", lambda q, k: entries)

    out = search.arxiv_search("rag", "r1q1", k=2)
    assert [s.url for s in out] == [
        "https://arxiv.org/abs/2005.11401",
        "https://arxiv.org/abs/2301.00001",
    ]
    assert len(out[0].snippet) <= search.MAX_SNIPPET_CHARS and out[0].snippet.endswith("…")


@pytest.mark.parametrize("query,k", [("   ", 3), ("rag", 0), ("rag", -1)])
def test_arxiv_search_empty_query_or_non_positive_k_makes_no_calls(monkeypatch, query, k):
    called = False

    def fake(q, n):
        nonlocal called
        called = True
        return ARXIV_ENTRIES

    monkeypatch.setattr(search, "_arxiv_search", fake)
    assert search.arxiv_search(query, "r1q1", k=k) == []
    assert not called


def test_arxiv_search_error_returns_empty_list(monkeypatch):
    def boom(q, k):
        raise RuntimeError("arXiv zaman aşımı")

    monkeypatch.setattr(search, "_arxiv_search", boom)
    assert search.arxiv_search("rag", "r1q1", k=3) == []


def test_arxiv_search_uses_cache_and_rewrites_sub_question_id(monkeypatch, search_cache):
    search_cache("on")
    calls = 0

    def fake(q, k):
        nonlocal calls
        calls += 1
        return ARXIV_ENTRIES[:1]

    monkeypatch.setattr(search, "_arxiv_search", fake)
    first = search.arxiv_search("RAG", "r1q1", k=2)
    second = search.arxiv_search("  rag  ", "r2q3", k=2)

    assert calls == 1
    assert first[0].sub_question_id == "r1q1"
    assert second[0].sub_question_id == "r2q3"
    assert second[0].url == first[0].url


def test_arxiv_provider_bridge_without_network(monkeypatch):
    """_arxiv_search fonksiyonunun arxiv kütüphanesiyle köprüsünü sahte modülle doğrular."""

    class FakeAuthor:
        def __init__(self, name):
            self.name = name

    class FakeResult:
        entry_id = "http://arxiv.org/abs/2005.11401v4"
        title = "RAG Paper"
        summary = "Short abstract."
        published = datetime(2020, 5, 22)
        authors = [FakeAuthor("Patrick Lewis")]

        def get_short_id(self):
            return "2005.11401v4"

    class FakeClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        def results(self, q):
            return [FakeResult()]

    class FakeSearch:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    fake_mod = types.SimpleNamespace(
        Client=FakeClient,
        Search=FakeSearch,
        SortCriterion=types.SimpleNamespace(Relevance="relevance"),
    )
    monkeypatch.setitem(sys.modules, "arxiv", fake_mod)
    monkeypatch.setattr(search, "_arxiv_wait_turn", lambda: None)

    out = search.arxiv_search("rag", "r1q1", k=1)
    assert len(out) == 1
    assert out[0].url == "https://arxiv.org/abs/2005.11401"
    assert out[0].kind == "arxiv"
    assert "2020 · Patrick Lewis" in out[0].snippet


def test_arxiv_search_caps_provider_limit_at_20(monkeypatch):
    seen_limits: list[int] = []

    def fake(q, limit):
        seen_limits.append(limit)
        return []

    monkeypatch.setattr(search, "_arxiv_search", fake)
    search.arxiv_search("rag", "r1q1", k=15)
    assert seen_limits == [20]


def test_arxiv_wait_turn_enforces_min_interval(monkeypatch):
    assert search.ARXIV_MIN_INTERVAL >= 3.0
    slept: list[float] = []
    now = [100.0]

    def fake_monotonic():
        return now[0]

    def fake_sleep(dt):
        slept.append(dt)
        now[0] += dt

    monkeypatch.setattr(search, "_arxiv_last", 99.0)
    monkeypatch.setattr(search.time, "monotonic", fake_monotonic)
    monkeypatch.setattr(search.time, "sleep", fake_sleep)

    search._arxiv_wait_turn()
    assert len(slept) == 1
    assert slept[0] == pytest.approx(search.ARXIV_MIN_INTERVAL - 1.0)
