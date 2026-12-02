import sys
from pathlib import Path

import httpx
import pytest

from tools import fetch
from tools.pdf import pdf_to_text

FIXTURES = Path(__file__).parent / "fixtures"


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_pdf_to_text_reads_all_pages_from_fixture():
    data = (FIXTURES / "sample_paper.pdf").read_bytes()
    text = pdf_to_text(data)
    flat = " ".join(text.split())
    assert "Retrieval-Augmented Generation for Research Assistants" in flat
    assert "verbatim quotes" in flat
    assert "Evaluation Results" in flat
    assert "42 percent across 15 benchmark questions" in flat


def test_pdf_to_text_respects_max_pages():
    data = (FIXTURES / "sample_paper.pdf").read_bytes()
    text = pdf_to_text(data, max_pages=1)
    assert "Retrieval-Augmented Generation" in text
    assert "Evaluation Results" not in text


@pytest.mark.parametrize("bad", [b"", b"not a valid pdf file", b"%PDF-1.4\ncorrupted"])
def test_pdf_to_text_invalid_or_empty_returns_empty(bad):
    assert pdf_to_text(bad) == ""


def test_fetch_text_routes_application_pdf_to_pdf_to_text():
    pdf_bytes = (FIXTURES / "sample_paper.pdf").read_bytes()

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=pdf_bytes, headers={"Content-Type": "application/pdf"})

    with _client(handler) as client:
        text = fetch.fetch_text("https://arxiv.org/pdf/2005.11401.pdf", http=client)

    flat = " ".join(text.split())
    assert "Retrieval-Augmented Generation" in flat
    assert "42 percent across 15 benchmark questions" in flat


def test_fetch_text_detects_pdf_magic_bytes_with_octet_stream():
    pdf_bytes = (FIXTURES / "sample_paper.pdf").read_bytes()

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=pdf_bytes, headers={"Content-Type": "application/octet-stream"})

    with _client(handler) as client:
        text = fetch.fetch_text("https://ornek.com/makale", http=client)

    assert "Evaluation Results" in text


def test_missing_pymupdf_returns_empty_without_raising(monkeypatch):
    pdf_bytes = (FIXTURES / "sample_paper.pdf").read_bytes()
    monkeypatch.setitem(sys.modules, "pymupdf", None)

    assert pdf_to_text(pdf_bytes) == ""

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=pdf_bytes, headers={"Content-Type": "application/pdf"})

    with _client(handler) as client:
        assert fetch.fetch_text("https://arxiv.org/pdf/2005.11401.pdf", http=client) == ""
