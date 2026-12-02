import pytest

from graph.state import Source
from tools import cache


def _src(url, sid="q1"):
    return Source(url=url, title="T " + url, snippet="s", kind="web", sub_question_id=sid)


@pytest.fixture
def fn():
    calls = []
    result = [[_src("https://a.com/1"), _src("https://a.com/2")]]

    @cache.cached("web")
    def search(query, sub_question_id, k=4):
        calls.append((query, sub_question_id, k))
        return [s.model_copy(update={"sub_question_id": sub_question_id}) for s in result[0]]

    search.calls, search.result = calls, result
    return search


def test_second_call_comes_from_cache(search_cache, fn):
    search_cache()
    first = fn("RAG nedir", "r1q1")
    second = fn("  rag   NEDİR ", "r2q3")  # boşluk ve büyük/küçük harf aynı anahtar
    assert len(fn.calls) == 1
    assert [s.url for s in second] == [s.url for s in first]
    assert all(s.sub_question_id == "r2q3" for s in second)  # kimlik çağırandan gelir


def test_k_is_part_of_key(search_cache, fn):
    search_cache()
    fn("q", "a", k=2)
    fn("q", "a", k=3)
    fn("q", "a", 3)
    assert [c[2] for c in fn.calls] == [2, 3]


def test_tools_do_not_share_entries(search_cache, fn):
    search_cache()
    fn("q", "a")

    @cache.cached("semantic_scholar")
    def other(query, sub_question_id, k=4):
        return []

    assert other("q", "a") == []


def test_empty_results_are_not_cached(search_cache, fn):
    search_cache()
    fn.result[0] = []
    fn("q", "a")
    fn("q", "a")
    assert len(fn.calls) == 2


def test_expired_entry_is_refreshed(search_cache, fn, monkeypatch):
    search_cache(ttl_hours=1)
    fn("q", "a")
    now = cache.time.time()
    monkeypatch.setattr(cache.time, "time", lambda: now + 2 * 3600)
    fn("q", "a")
    assert len(fn.calls) == 2


def test_off_mode_always_searches(search_cache, fn):
    search_cache("off")
    fn("q", "a")
    fn("q", "a")
    assert len(fn.calls) == 2


def test_offline_mode_reads_stale_and_never_searches(search_cache, fn, monkeypatch):
    search_cache(ttl_hours=1)
    fn("q", "a")
    search_cache("offline", ttl_hours=1)
    now = cache.time.time()
    monkeypatch.setattr(cache.time, "time", lambda: now + 100 * 3600)
    assert len(fn("q", "a")) == 2  # süresi geçmiş ama offline'da geçerli
    assert fn("başka", "a") == []  # kayıt yok: ağa gitmeden boş
    assert len(fn.calls) == 1


def test_broken_cache_falls_back_to_search(search_cache, fn, monkeypatch):
    search_cache()

    def boom(*a, **kw):
        raise OSError("disk dolu")

    monkeypatch.setattr(cache, "get", boom)
    assert len(fn("q", "a")) == 2 and len(fn.calls) == 1


def test_stats_and_clear(search_cache, fn, capsys):
    search_cache()
    fn("q1", "a")
    fn("q2", "a")
    assert cache.stats() == {"web": 2}
    assert cache.main(["stats"]) == 0 and "web: 2 kayıt" in capsys.readouterr().out
    assert cache.clear("arxiv") == 0
    assert cache.clear() == 2 and cache.stats() == {}


def test_search_functions_are_wrapped():
    from tools import search

    assert search.web_search.__wrapped__.__name__ == "web_search"
    assert search.semantic_scholar_search.__wrapped__.__name__ == "semantic_scholar_search"


def test_close_releases_connections(search_cache, fn):
    search_cache()
    fn("q", "a")
    assert cache._conns
    cache.close()
    assert not cache._conns
    assert len(fn("q", "a")) == 2 and len(fn.calls) == 1  # yeniden açılır, kayıt duruyor
