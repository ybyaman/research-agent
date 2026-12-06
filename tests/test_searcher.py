"""Searcher'ın gerçek mod karışımı: arama fonksiyonları taklit edilir, ağa çıkılmaz."""

import dataclasses

import pytest

from agents import searcher
from config import settings
from graph.state import SearchTask, Source, SubQuestion


def _src(url: str, kind: str = "web") -> Source:
    return Source(url=url, title=url, snippet="", kind=kind, sub_question_id="r1q1")


@pytest.fixture
def real_mode(monkeypatch):
    monkeypatch.setattr(searcher, "settings", dataclasses.replace(settings, llm_mode="real", sources_per_question=4))


@pytest.fixture
def calls(monkeypatch):
    """Arama fonksiyonlarını taklit eder; verilen sonuçları döndürür ve çağrıları kaydeder."""
    log: dict[str, tuple] = {}
    results: dict[str, list[Source]] = {"web": [], "s2": [], "arxiv": []}

    def fake(name):
        def _f(query, sub_question_id, k):
            log[name] = (query, sub_question_id, k)
            return results[name][:k]

        return _f

    monkeypatch.setattr(searcher, "web_search", fake("web"))
    monkeypatch.setattr(searcher, "semantic_scholar_search", fake("s2"))
    monkeypatch.setattr(searcher, "arxiv_search", fake("arxiv"))
    return log, results


def _task(query_en: str = "rag limitations") -> SearchTask:
    return SearchTask(question="Soru", sub_question=SubQuestion(id="r1q1", text="RAG sınırları", query_en=query_en))


def test_mix_is_two_web_two_academic(real_mode, calls):
    log, results = calls
    results["web"] = [_src(f"https://w{i}.com") for i in range(4)]
    results["s2"] = [_src("https://s2.org/a", "semantic_scholar"), _src("https://s2.org/b", "semantic_scholar")]
    results["arxiv"] = [_src("https://arxiv.org/abs/1", "arxiv"), _src("https://arxiv.org/abs/2", "arxiv")]

    out = searcher.run(_task())["sources"]

    assert [s.url for s in out] == ["https://w0.com", "https://w1.com", "https://s2.org/a", "https://arxiv.org/abs/1"]


def test_uses_query_en_and_falls_back_to_text(real_mode, calls):
    log, _ = calls
    searcher.run(_task())
    assert {q for q, _, _ in log.values()} == {"rag limitations"}

    searcher.run(_task(query_en=""))
    assert {q for q, _, _ in log.values()} == {"RAG sınırları"}


def test_missing_academic_is_filled_with_web(real_mode, calls):
    _, results = calls
    results["web"] = [_src(f"https://w{i}.com") for i in range(4)]
    results["arxiv"] = [_src("https://arxiv.org/abs/1", "arxiv")]

    out = searcher.run(_task())["sources"]

    assert len(out) == 4
    assert [s.kind for s in out].count("arxiv") == 1


def test_unreadable_and_duplicate_urls_are_dropped(real_mode, calls):
    _, results = calls
    results["web"] = [
        _src("https://www.youtube.com/watch?v=x"),
        _src("https://arxiv.org/abs/1?utm_source=x"),
        _src("https://w1.com"),
        _src("https://w2.com"),
    ]
    results["s2"] = [_src("https://arxiv.org/abs/1", "semantic_scholar")]
    results["arxiv"] = [_src("https://arxiv.org/abs/1", "arxiv")]

    out = searcher.run(_task())["sources"]

    urls = [s.url for s in out]
    assert "https://www.youtube.com/watch?v=x" not in urls
    assert sum("arxiv.org/abs/1" in u for u in urls) == 1


def test_ad_urls_are_dropped_even_from_cached_results(real_mode, calls):
    _, results = calls
    results["web"] = [_src("https://www.bing.com/aclick?ld=x"), _src("https://w1.com"), _src("https://w2.com")]
    out = searcher.run(_task())["sources"]
    assert [s.url for s in out] == ["https://w1.com", "https://w2.com"]


def test_all_providers_empty_returns_empty(real_mode, calls):
    assert searcher.run(_task())["sources"] == []


def test_mock_mode_does_not_search(monkeypatch, calls):
    monkeypatch.setattr(searcher, "settings", dataclasses.replace(settings, llm_mode="mock"))
    log, _ = calls
    out = searcher.run(_task())["sources"]
    assert len(out) == 2 and log == {}
