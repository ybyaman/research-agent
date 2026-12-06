import dataclasses
import os
import threading

import httpx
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


def test_same_arxiv_paper_counts_once(providers):
    hits = [
        {"url": "https://arxiv.org/pdf/2510.11394"},
        {"url": "https://arxiv.org/html/2510.11394v1"},
        {"url": "https://ar5iv.labs.arxiv.org/html/2510.11394"},
        {"url": "https://www.alphaxiv.org/abs/2510.11394v1"},
        {"url": "https://a.com/1"},
    ]
    providers(tavily=hits)
    out = search.web_search("q", "r1q1", k=2)
    assert [s.url for s in out] == ["https://arxiv.org/pdf/2510.11394", "https://a.com/1"]


@pytest.mark.parametrize(
    "url",
    [
        "https://www.bing.com/aclick?ld=e8Jk&u=aHR0cHM",
        "https://duckduckgo.com/y.js?ad_provider=bingv7aa&u3=x",
        "https://www.google.com/aclk?sa=l&ai=x",
        "https://www.googleadservices.com/pagead/aclk?sa=L",
        "https://ad.doubleclick.net/ddm/clk/1",
    ],
)
def test_ad_urls_are_detected(url):
    assert search.is_ad_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://www.bing.com/search?q=rag",
        "https://duckduckgo.com/?q=rag",
        "https://arxiv.org/abs/2005.11401",
        "https://blog.example.com/aclick-nedir",
        "",
    ],
)
def test_normal_urls_are_not_ads(url):
    assert not search.is_ad_url(url)


def test_ad_results_are_dropped_and_k_still_filled(providers):
    hits = [
        {"href": "https://www.bing.com/aclick?ld=x", "title": "Reklam"},
        {"href": "https://a.com/1"},
        {"href": "https://b.com/2"},
    ]
    providers(ddg=hits, key="")
    out = search.web_search("q", "r1q1", k=2)
    assert [s.url for s in out] == ["https://a.com/1", "https://b.com/2"]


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


# --------------------------------------------------------------------------- #
# Semantic Scholar
# --------------------------------------------------------------------------- #

PAPERS = [
    {
        "title": "Özetsiz makale",
        "url": "https://www.semanticscholar.org/paper/aaa",
        "externalIds": {},
    },
    {
        "title": "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks",
        "url": "https://www.semanticscholar.org/paper/rag",
        "externalIds": {"ArXiv": "2005.11401", "DOI": "10.48550/arXiv.2005.11401"},
        "openAccessPdf": {"url": ""},
        "year": 2020,
        "citationCount": 22022,
        "authors": [{"name": "Patrick Lewis"}, {"name": "Ethan Perez"}],
        "abstract": "Large pre-trained language models store factual knowledge.",
    },
    {
        "title": "Açık erişimli",
        "url": "https://www.semanticscholar.org/paper/oa",
        "externalIds": {"DOI": "10.1/oa"},
        "openAccessPdf": {"url": "https://example.org/oa.pdf"},
        "tldr": {"text": "Kısa özet."},
    },
    {"title": "Yalnızca DOI", "externalIds": {"DOI": "10.1/doi"}, "abstract": "Bir özet."},
    {"title": "", "url": "https://www.semanticscholar.org/paper/bos"},
    "bozuk kayıt",
]


@pytest.fixture
def s2(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr(search.time, "sleep", sleeps.append)

    def use(*results, key=""):
        p = Provider(None)
        queue = list(results)

        def fake(*args):
            p.calls.append(args)
            r = queue.pop(0) if len(queue) > 1 else queue[0]
            if isinstance(r, Exception):
                raise r
            return r

        monkeypatch.setattr(search, "_s2_search", fake)
        monkeypatch.setattr(search, "settings",
                            dataclasses.replace(settings, semantic_scholar_api_key=key))
        return p, sleeps

    return use


def test_s2_builds_sources_with_best_url_and_meta(s2):
    p, _ = s2(PAPERS, key="s2-key")
    out = search.semantic_scholar_search("retrieval augmented generation", "r1q2", k=5)
    assert [s.url for s in out] == [
        "https://arxiv.org/abs/2005.11401",  # arXiv öncelikli: arxiv_search ile tekilleşir
        "https://example.org/oa.pdf",  # açık erişimli PDF, DOI'den önce
        "https://doi.org/10.1/doi",
        "https://www.semanticscholar.org/paper/aaa",  # özetsiz en sona
    ]
    assert all(s.kind == "semantic_scholar" and s.sub_question_id == "r1q2" for s in out)
    assert out[0].snippet.startswith("2020 · Patrick Lewis vd. · 22022 atıf. Large pre-trained")
    assert out[1].snippet == "Kısa özet."  # özet yoksa tldr
    assert p.calls == [("retrieval augmented generation", 10, "s2-key")]


def test_s2_snippet_has_no_double_period(s2):
    paper = {"title": "T", "externalIds": {"ArXiv": "1"}, "year": 2020,
             "authors": [{"name": "A"}, {"name": "B"}], "abstract": "Özet."}
    s2([paper])
    assert search.semantic_scholar_search("q", "r1q1")[0].snippet == "2020 · A vd. Özet."


def test_s2_respects_k(s2):
    s2(PAPERS)
    out = search.semantic_scholar_search("q", "r1q1", k=2)
    assert [s.url for s in out] == ["https://arxiv.org/abs/2005.11401", "https://example.org/oa.pdf"]


def test_s2_retries_on_rate_limit_then_succeeds(s2):
    p, sleeps = s2(search.RateLimited("429"), PAPERS)
    assert len(search.semantic_scholar_search("q", "r1q1")) == 3
    assert len(p.calls) == 2 and sleeps == [search.S2_BACKOFF]


def test_s2_gives_up_after_retries(s2):
    p, sleeps = s2(search.RateLimited("429"))
    assert search.semantic_scholar_search("q", "r1q1") == []
    assert len(p.calls) == search.S2_RETRIES + 1
    assert sleeps == [search.S2_BACKOFF * 2**i for i in range(search.S2_RETRIES)]


def test_s2_other_errors_return_empty_without_retry(s2):
    p, sleeps = s2(ConnectionError("ağ yok"))
    assert search.semantic_scholar_search("q", "r1q1") == []
    assert len(p.calls) == 1 and sleeps == []


@pytest.mark.parametrize("query,k", [("  ", 3), ("q", 0)])
def test_s2_empty_query_or_k_makes_no_calls(s2, query, k):
    p, _ = s2(PAPERS)
    assert search.semantic_scholar_search(query, "r1q1", k=k) == []
    assert p.calls == []


def test_s2_http_layer(monkeypatch):
    seen = {}

    def fake_get(url, params, headers, timeout):
        seen.update(url=url, params=params, headers=headers)
        status = 429 if params["query"] == "kota" else 200
        return httpx.Response(status, json={"data": PAPERS[:2]}, request=httpx.Request("GET", url))

    monkeypatch.setattr(search.httpx, "get", fake_get)
    monkeypatch.setattr(search, "_s2_wait_turn", lambda: None)
    assert len(search._s2_search("rag", 4, "anahtar")) == 2
    assert seen["params"]["limit"] == 4 and seen["headers"] == {"x-api-key": "anahtar"}
    search._s2_search("rag", 4, "")
    assert seen["headers"] == {}
    with pytest.raises(search.RateLimited):
        search._s2_search("kota", 4, "")


def test_s2_requests_are_spaced_across_threads(monkeypatch):
    clock = [100.0]
    sleeps: list[float] = []

    def fake_sleep(sec):
        sleeps.append(round(sec, 3))
        clock[0] += sec

    monkeypatch.setattr(search.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(search.time, "sleep", fake_sleep)
    monkeypatch.setattr(search, "_s2_last", 0.0)
    threads = [threading.Thread(target=search._s2_wait_turn) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sleeps == [search.S2_MIN_INTERVAL] * 2  # ilki beklemez, sonrakiler sıraya girer


@pytest.mark.skipif(not os.getenv("RUN_NETWORK_TESTS"), reason="RUN_NETWORK_TESTS=1 ile çalışır")
def test_real_semantic_scholar():
    out = search.semantic_scholar_search("retrieval augmented generation", "r1q1", k=3)
    assert 1 <= len(out) <= 3 and all(s.kind == "semantic_scholar" for s in out)


# --------------------------------------------------------------------------- #
# ddgs arka uçları
# --------------------------------------------------------------------------- #


@pytest.fixture
def fake_ddgs(monkeypatch):
    import sys
    import types

    def use(**by_backend):
        calls: list[str] = []

        class DDGS:
            def text(self, query, max_results, backend):
                calls.append(backend)
                r = by_backend.get(backend, [])
                if isinstance(r, Exception):
                    raise r
                return r

        monkeypatch.setitem(sys.modules, "ddgs", types.SimpleNamespace(DDGS=DDGS))
        return calls

    return use


def test_ddg_uses_first_backend_with_results(fake_ddgs):
    calls = fake_ddgs(auto=DDG_HITS)
    assert search._ddg_search("q", 3) == DDG_HITS and calls == ["auto"]


def test_ddg_falls_back_to_bing_on_error(fake_ddgs):
    calls = fake_ddgs(auto=RuntimeError("No results found."), bing=DDG_HITS)
    assert search._ddg_search("q", 3) == DDG_HITS and calls == ["auto", "bing"]


def test_ddg_falls_back_to_bing_on_empty(fake_ddgs):
    calls = fake_ddgs(auto=[], bing=DDG_HITS)
    assert search._ddg_search("q", 3) == DDG_HITS and calls == ["auto", "bing"]


def test_ddg_one_error_one_empty_returns_empty(fake_ddgs):
    fake_ddgs(auto=RuntimeError("x"), bing=[])
    assert search._ddg_search("q", 3) == []


def test_ddg_all_errors_raise_last(fake_ddgs):
    fake_ddgs(auto=RuntimeError("ilk"), bing=ConnectionError("son"))
    with pytest.raises(ConnectionError, match="son"):
        search._ddg_search("q", 3)
