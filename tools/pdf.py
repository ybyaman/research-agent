"""PDF'ten metin çıkarma (Rol B).

Sözleşme:
    pdf_to_text(data: bytes) -> str
    PyMuPDF (pymupdf) ile bellekten okur; bozuk/boş PDF veya hata durumunda
    loglar ve "" döndürür (akışı kırmaz).
"""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)

MAX_PAGES = 40  # çok uzun PDF'lerde süreyi ve belleği sınırlamak için


def _short(err: Exception) -> str:
    return f"{type(err).__name__}: {err}"[:200]


def pdf_to_text(data: bytes, *, max_pages: int = MAX_PAGES) -> str:
    """PDF baytlarından sayfa sırasıyla düz metin çıkarır. Başarısızsa ''."""
    if not data:
        return ""

    try:
        import pymupdf

        with pymupdf.open(stream=bytes(data), filetype="pdf") as doc:
            pages: list[str] = []
            for i, page in enumerate(doc):
                if i >= max_pages:
                    break
                text = (page.get_text("text") or "").strip()
                if text:
                    pages.append(text)
            return "\n\n".join(pages).strip()
    except Exception as e:
        log.warning("PDF okunamadı (%s)", _short(e))
        return ""
