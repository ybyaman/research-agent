import httpx

from tools import fetch, fetch_cache


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_second_fetch_comes_from_cache(page_cache):
    page_cache()
    calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, text="İlk indirme metni.", headers={"Content-Type": "text/plain"})

    with _client(handler) as client:
        first = fetch.fetch_text("https://ornek.com/makale", http=client)
        second = fetch.fetch_text(
            "https://ORNEK.com/makale/?utm_source=demo&fbclid=1#bolum",
            http=client,
        )

    assert calls == 1
    assert first == "İlk indirme metni."
    assert second == first


def test_query_order_normalized_but_different_params_kept_separate(page_cache):
    page_cache()
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url))
        return httpx.Response(200, text=f"sayfa:{req.url.query}", headers={"Content-Type": "text/plain"})

    with _client(handler) as client:
        a = fetch.fetch_text("https://ornek.com/ara?a=1&b=2", http=client)
        b = fetch.fetch_text("https://ornek.com/ara?b=2&a=1&ref=nav", http=client)
        c = fetch.fetch_text("https://ornek.com/ara?a=1&b=3", http=client)

    assert len(calls) == 2
    assert a == b
    assert c != a


def test_arxiv_abs_and_pdf_do_not_collide(page_cache):
    page_cache()
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url))
        return httpx.Response(200, text=f"icerik:{req.url.path}", headers={"Content-Type": "text/plain"})

    with _client(handler) as client:
        abs_text = fetch.fetch_text("https://arxiv.org/abs/2005.11401", http=client)
        pdf_text = fetch.fetch_text("https://arxiv.org/pdf/2005.11401.pdf", http=client)

    assert len(calls) == 2
    assert abs_text != pdf_text


def test_empty_and_failed_fetches_are_not_cached(page_cache):
    page_cache()
    responses = [
        httpx.Response(500, text="hata"),
        httpx.Response(200, text="   ", headers={"Content-Type": "text/plain"}),
        httpx.Response(200, text="Sonunda geldi.", headers={"Content-Type": "text/plain"}),
    ]
    calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        resp = responses[calls]
        calls += 1
        return resp

    with _client(handler) as client:
        assert fetch.fetch_text("https://ornek.com/gecici", http=client) == ""
        assert fetch.fetch_text("https://ornek.com/gecici", http=client) == ""
        assert fetch.fetch_text("https://ornek.com/gecici", http=client) == "Sonunda geldi."
        assert fetch.fetch_text("https://ornek.com/gecici", http=client) == "Sonunda geldi."

    assert calls == 3


def test_expired_entry_is_refreshed(page_cache, monkeypatch):
    page_cache(ttl_hours=1)
    calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, text=f"surum-{calls}", headers={"Content-Type": "text/plain"})

    with _client(handler) as client:
        assert fetch.fetch_text("https://ornek.com/haber", http=client) == "surum-1"
        now = fetch_cache.time.time()
        monkeypatch.setattr(fetch_cache.time, "time", lambda: now + 2 * 3600)
        assert fetch.fetch_text("https://ornek.com/haber", http=client) == "surum-2"

    assert calls == 2


def test_off_mode_always_fetches(page_cache):
    page_cache("off")
    calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, text="taze", headers={"Content-Type": "text/plain"})

    with _client(handler) as client:
        fetch.fetch_text("https://ornek.com/a", http=client)
        fetch.fetch_text("https://ornek.com/a", http=client)

    assert calls == 2


def test_offline_mode_reads_stale_and_never_fetches(page_cache, monkeypatch):
    page_cache(ttl_hours=1)
    calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, text="kayitli sayfa", headers={"Content-Type": "text/plain"})

    with _client(handler) as client:
        assert fetch.fetch_text("https://ornek.com/kayitli", http=client) == "kayitli sayfa"
        page_cache("offline", ttl_hours=1)
        now = fetch_cache.time.time()
        monkeypatch.setattr(fetch_cache.time, "time", lambda: now + 100 * 3600)
        assert fetch.fetch_text("https://ornek.com/kayitli", http=client) == "kayitli sayfa"
        assert fetch.fetch_text("https://ornek.com/yok", http=client) == ""

    assert calls == 1


def test_empty_fetch_cache_follows_search_cache_mode(page_cache):
    page_cache("", search_mode="offline")
    assert fetch_cache.mode() == "offline"
    called = False

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, text="ok", headers={"Content-Type": "text/plain"})

    with _client(handler) as client:
        assert fetch.fetch_text("https://ornek.com/offline", http=client) == ""

    assert not called


def test_broken_cache_falls_back_in_on_mode_and_stays_offline_in_offline_mode(page_cache, monkeypatch):
    page_cache("on")

    def boom(*a, **kw):
        raise OSError("disk dolu")

    monkeypatch.setattr(fetch_cache, "get", boom)
    calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, text="yedek", headers={"Content-Type": "text/plain"})

    with _client(handler) as client:
        assert fetch.fetch_text("https://ornek.com/x", http=client) == "yedek"
        assert calls == 1

        page_cache("offline")
        assert fetch.fetch_text("https://ornek.com/x", http=client) == ""
        assert calls == 1


def test_stats_clear_and_close(page_cache, capsys):
    page_cache()
    fetch_cache.put("https://ornek.com/1", "abc")
    fetch_cache.put("https://ornek.com/2", "defgh")

    assert fetch_cache.stats() == {"pages": 2, "chars": 8}
    assert fetch_cache.main(["stats"]) == 0
    assert "2 sayfa" in capsys.readouterr().out

    assert fetch_cache._conns
    fetch_cache.close()
    assert not fetch_cache._conns
    assert fetch_cache.get("https://ornek.com/1", max_age=None) == "abc"

    assert fetch_cache.clear() == 2
    assert fetch_cache.stats() == {"pages": 0, "chars": 0}
    assert fetch_cache.main(["clear"]) == 0
