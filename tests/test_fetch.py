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


@pytest.mark.parametrize(
    "url",
    [
        "https://arxiv.org/abs/2005.11401",
        "https://arxiv.org/pdf/2005.11401.pdf",
        "https://en.wikipedia.org/wiki/Retrieval-augmented_generation",
        "https://docs.python.org/3/library/urllib.parse.html",
        "https://notyoutube.com/article",  # kısmi alan adı eşleşmesine düşmemeli
        "https://ornek.com/sayfa?ref=video.mp4",  # query içindeki uzantı path değil
    ],
)
def test_is_readable_allows_articles_and_pdfs(url):
    assert fetch.is_readable(url) is True


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://m.youtube.com/shorts/abc",
        "https://youtu.be/dQw4w9WgXcQ",
        "https://vimeo.com/12345",
        "https://www.tiktok.com/@user/video/1",
        "https://www.instagram.com/p/abc/",
        "https://x.com/user/status/123",
        "https://twitter.com/user/status/123",
        "https://www.linkedin.com/posts/abc",
        "https://tr.pinterest.com/pin/123",
        "https://open.spotify.com/episode/123",
        "https://www.sciencedirect.com/science/article/pii/S2666920X25001699",
        "https://www.researchgate.net/publication/389430090_AI_Tutors",
        "https://www.computer.org/csdl/proceedings-article/fie/2026/11807323",
        "https://ieeexplore.ieee.org/document/123456",
        "https://dl.acm.org/doi/10.1145/123456",
        "https://www.reddit.com/r/MachineLearning/comments/abc/",
        "https://www.quora.com/What-is-RAG",
        "https://www.btkakademi.gov.tr/portal/public/kurs",
        "https://ornek.com/gorsel.PNG",
        "https://ornek.com/video.mp4?download=1",
        "https://ornek.com/arsiv.zip",
        "https://ornek.com/sunum.pptx",
        "https://ornek.com/rapor.docx",
        "https://ornek.com/tablo.xlsx",
        "",
        "ftp://ornek.com/dosya",
        "https:///sadece-yol",
    ],
)
def test_is_readable_rejects_unreadable_urls(url):
    assert fetch.is_readable(url) is False


def test_fetch_text_skips_unreadable_url_without_request():
    called = False

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, text="ok")

    with _client(handler) as client:
        assert fetch.fetch_text("https://www.youtube.com/watch?v=123", http=client) == ""
    assert not called


def test_fetch_turkish_windows1254_without_charset_header_preserves_chars():
    html_str = (
        '<!DOCTYPE html><html lang="tr"><head>'
        '<meta http-equiv="Content-Type" content="text/html; charset=windows-1254">'
        "<title>Türkçe Makale</title></head><body><article>"
        "<h1>Doğal Dil İşleme ve Küçük Modeller</h1>"
        "<p>Günümüzde küçük dil modelleri çağdaş araştırma araçlarında yüksek doğruluk "
        "sağlamakta ve Türkçe karakterleri (ğ, ş, ı, İ, ö, ü, ç) doğru işlemektedir. "
        "Bağlam penceresi optimize edildiğinde uydurma oranı belirgin biçimde düşer.</p>"
        "</article></body></html>"
    )
    raw = html_str.encode("cp1254")

    def handler(req: httpx.Request) -> httpx.Response:
        # charset başlığı bilerek yok: trafilatura ham baytlardan cp1254'ü algılamalı
        return httpx.Response(200, content=raw, headers={"Content-Type": "text/html"})

    with _client(handler) as client:
        text = fetch.fetch_text("https://ornek.com/cp1254", http=client)

    assert "çağdaş araştırma" in text
    assert "Türkçe karakterleri" in text
