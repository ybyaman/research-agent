import dataclasses
import os

import pytest

from config import settings
from tools import search


class Provider:
    """Sahte arama sağlayıcısı: sonuç listesi döner ya da hata fırlatır, çağrıları sayar."""

    def __init__(self, result):
        self.result = result
        self.calls: list[tuple] = []

    def __call__(self, *args):
        self.calls.append(args)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


TAVILY_HITS = [
    {"url": "https://a.com/rag", "title": "RAG nedir", "content": "Retrieval augmented generation."},
    {"url": "https://b.com/x", "title": "Başka", "content": "İkinci sonuç."},
]
DDG_HITS = [{"href": "https://ddg.com/1", "title": "DDG sonucu", "body": "Yedekten gelen özet."}]


@pytest.fixture
def providers(monkeypatch):
    def use(tavily=TAVILY_HITS, ddg=DDG_HITS, key="tvly-test"):
        t, d = Provider(tavily), Provider(ddg)
        monkeypatch.setattr(search, "_tavily_search", t)
        monkeypatch.setattr(search, "_ddg_search", d)
        monkeypatch.setattr(search, "settings", dataclasses.replace(settings, tavily_api_key=key))
        return t, d

    return use


def test_uses_tavily_when_key_present(providers):
    t, d = providers()
    out = search.web_search("RAG nedir", "r1q1", k=4)
    assert [s.url for s in out] == ["https://a.com/rag", "https://b.com/x"]
    assert all(s.kind == "web" and s.sub_question_id == "r1q1" for s in out)
    assert out[0].snippet == "Retrieval augmented generation."
    assert t.calls == [("RAG nedir", 8, "tvly-test")] and d.calls == []  # elemeler için 2k istenir


def test_without_key_goes_straight_to_ddg(providers):
    t, d = providers(key="")
    out = search.web_search("RAG nedir", "r1q1")
    assert [s.url for s in out] == ["https://ddg.com/1"] and out[0].snippet == "Yedekten gelen özet."
    assert t.calls == [] and len(d.calls) == 1


def test_tavily_error_falls_back_to_ddg(providers):
    _, d = providers(tavily=RuntimeError("429 Too Many Requests"))
    assert [s.url for s in search.web_search("q", "r1q1")] == ["https://ddg.com/1"]
    assert len(d.calls) == 1


def test_empty_tavily_result_falls_back_to_ddg(providers):
    providers(tavily=[])
    assert [s.url for s in search.web_search("q", "r1q1")] == ["https://ddg.com/1"]


def test_both_failing_returns_empty_list(providers):
    providers(tavily=RuntimeError("kota"), ddg=ConnectionError("ağ yok"))
    assert search.web_search("q", "r1q1") == []


def test_results_are_cleaned_deduped_and_capped(providers):
    hits = [
        {"url": "ftp://eski.com/dosya", "title": "geçersiz şema"},
        {"url": "", "title": "boş"},
        "bozuk kayıt",
        {"url": "https://a.com/yazi?utm_source=x", "title": "  Çok   boşluklu\nbaşlık ", "content": "x " * 400},
        {"url": "https://a.com/yazi/", "title": "aynı sayfa"},
        {"url": "https://b.com/1"},
        {"url": "https://c.com/1", "title": "fazlası"},
    ]
    providers(tavily=hits)
    out = search.web_search("q", "r1q1", k=2)
    assert [s.url for s in out] == ["https://a.com/yazi?utm_source=x", "https://b.com/1"]
    assert out[0].title == "Çok boşluklu başlık"
    assert len(out[0].snippet) <= search.MAX_SNIPPET_CHARS and out[0].snippet.endswith("…")
    assert out[1].title == "https://b.com/1" and out[1].snippet == ""


def test_fetches_extra_so_filtering_still_fills_k(providers):
    hits = [{"url": "ftp://x"}, {"url": "https://a.com/1"}, {"url": "https://a.com/1/"},
            {"url": "https://b.com/2"}, {"url": "https://c.com/3"}]
    t, _ = providers(tavily=hits)
    out = search.web_search("q", "r1q1", k=3)
    assert [s.url for s in out] == ["https://a.com/1", "https://b.com/2", "https://c.com/3"]
    assert t.calls[0][1] == 6


def test_fetch_is_capped(providers):
    t, d = providers(key="")
    search.web_search("q", "r1q1", k=15)
    assert d.calls == [("q", search.MAX_FETCH)]


@pytest.mark.parametrize("query,k", [("   ", 4), ("q", 0)])
def test_empty_query_or_k_makes_no_calls(providers, query, k):
    t, d = providers()
    assert search.web_search(query, "r1q1", k=k) == []
    assert t.calls == [] and d.calls == []


@pytest.mark.skipif(not os.getenv("RUN_NETWORK_TESTS"), reason="RUN_NETWORK_TESTS=1 ile çalışır")
def test_real_ddg_search(monkeypatch):
    monkeypatch.setattr(search, "settings", dataclasses.replace(settings, tavily_api_key=""))
    out = search.web_search("retrieval augmented generation", "r1q1", k=3)
    assert 1 <= len(out) <= 3 and all(s.url.startswith("http") for s in out)
