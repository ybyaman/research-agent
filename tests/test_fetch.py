from pathlib import Path

import httpx
import pytest

from tools import fetch

FIXTURES = Path(__file__).parent / "fixtures"


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fetch_turkish_html_fixture_extracts_body_and_strips_noise():
    html = (FIXTURES / "article_rag.html").read_bytes()
    seen_headers: dict[str, str] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen_headers.update(dict(req.headers))
        return httpx.Response(200, content=html, headers={"Content-Type": "text/html; charset=utf-8"})

    with _client(handler) as client:
        text = fetch.fetch_text("https://ornek.com/rag-basarimi", http=client)

    assert "Retrieval-Augmented Generation" in text
    assert "yüzde 42" in text
    assert "tracking-script-noise" not in text
    assert "Telif Hakkı 2026" not in text
    assert seen_headers.get("user-agent") == fetch.USER_AGENT


def test_fetch_english_arxiv_fixture():
    html = (FIXTURES / "arxiv_abs.html").read_bytes()

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=html, headers={"Content-Type": "text/html; charset=utf-8"})

    with _client(handler) as client:
        text = fetch.fetch_text("https://arxiv.org/abs/2005.11401", http=client)

    assert "parametric and non-parametric memory" in text
    assert "three open domain QA tasks" in text


def test_fetch_empty_nav_fixture_returns_empty():
    html = (FIXTURES / "empty_nav.html").read_bytes()

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=html, headers={"Content-Type": "text/html"})

    with _client(handler) as client:
        text = fetch.fetch_text("https://ornek.com/bos", http=client)

    assert "window.__DATA__" not in text
    assert text == ""


def test_fetch_plain_text_supported():
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="  Düz metin içeriği.\n", headers={"Content-Type": "text/plain; charset=utf-8"})

    with _client(handler) as client:
        assert fetch.fetch_text("https://ornek.com/not.txt", http=client) == "Düz metin içeriği."


@pytest.mark.parametrize("url", ["", "   ", "ftp://ornek.com/a", "ornek.com/a"])
def test_invalid_url_returns_empty_without_request(url):
    called = False

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, text="ok")

    with _client(handler) as client:
        assert fetch.fetch_text(url, http=client) == ""
    assert not called


@pytest.mark.parametrize("status", [404, 500, 403])
def test_http_error_status_returns_empty(status):
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(status, text="hata")

    with _client(handler) as client:
        assert fetch.fetch_text("https://ornek.com/hata", http=client) == ""


def test_network_timeout_returns_empty():
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("zaman aşımı")

    with _client(handler) as client:
        assert fetch.fetch_text("https://ornek.com/yavas", http=client) == ""


def test_rejects_oversized_declared_content_length():
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=b"<html><body>kisa</body></html>",
            headers={"Content-Type": "text/html", "Content-Length": "999999"},
        )

    with _client(handler) as client:
        assert fetch.fetch_text("https://ornek.com/buyuk", max_bytes=1024, http=client) == ""


def test_rejects_oversized_streamed_body():
    body = b"<html><body><p>" + (b"a" * 2048) + b"</p></body></html>"

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=body, headers={"Content-Type": "text/html"})

    with _client(handler) as client:
        assert fetch.fetch_text("https://ornek.com/cok-buyuk", max_bytes=500, http=client) == ""


@pytest.mark.parametrize("ctype", ["image/png", "video/mp4", "application/octet-stream"])
def test_unsupported_content_type_returns_empty(ctype):
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"\x89PNG\r\n", headers={"Content-Type": ctype})

    with _client(handler) as client:
        assert fetch.fetch_text("https://ornek.com/dosya", http=client) == ""
