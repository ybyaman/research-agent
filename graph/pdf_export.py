"""Rapor Markdown'ını ağ veya LLM kullanmadan PDF'e dönüştürür."""

from __future__ import annotations

from html import escape
from urllib.parse import urlsplit

import pymupdf
from markdown_it import MarkdownIt

_CSS = """
body { font-family: sans-serif; font-size: 11pt; color: #202832; }
h1 { font-size: 20pt; color: #172b40; }
h2 { font-size: 15pt; color: #172b40; }
h3 { font-size: 12pt; color: #172b40; }
p { margin: 5pt 0 8pt; }
a { color: #174d83; }
blockquote { color: #475569; margin-left: 16pt; }
table { width: 100%; border-collapse: collapse; font-size: 10pt; }
th, td { border: 1px solid #cbd5e1; padding: 5pt; }
th { background-color: #e8eef5; }
pre { font-size: 9pt; white-space: pre-wrap; }
.ordered { margin-left: 12pt; }
.ordered-item { margin: 4pt 0; }
"""


def _safe_link(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        return parsed.scheme.lower() in {"http", "https"} and bool(parsed.hostname)
    except ValueError:
        return False


def _markdown_html(markdown: str) -> str:
    md = MarkdownIt("commonmark", {"html": False}).enable("table")
    md.validateLink = _safe_link
    # PDF üretimi uzak görsel indirmemeli veya yerel dosya okumamalı.
    md.renderer.rules["image"] = lambda tokens, idx, options, env: escape(tokens[idx].content)

    # MuPDF sıralı listeleri 1'den başlatabilir. Kaynakça numaraları atlamalı
    # olabileceğinden Markdown'daki gerçek numaraları görünür metin olarak koru.
    tokens = md.parse(markdown)
    for token in tokens:
        if token.type in {"ordered_list_open", "ordered_list_close"}:
            token.tag = "div"
            token.attrs = {"class": "ordered"} if token.nesting == 1 else {}
        elif token.type in {"list_item_open", "list_item_close"} and token.markup in {".", ")"}:
            token.tag = "div"
            if token.nesting == 1:
                token.attrs = {"class": "ordered-item"}

    def ordered_item(tokens, idx, options, env):
        token = tokens[idx]
        if token.tag == "div":
            return f'<div class="ordered-item">{escape(token.info)}. '
        return md.renderer.renderToken(tokens, idx, options, env)

    md.renderer.rules["list_item_open"] = ordered_item
    return md.renderer.render(tokens, md.options, {})


def markdown_to_pdf(markdown: str) -> bytes:
    """A4 PDF baytları döndürür; Streamlit download_button ile kullanılabilir."""
    html = _markdown_html(markdown) if markdown.strip() else "<p>Rapor boş.</p>"
    story = pymupdf.Story(html, user_css=_CSS)
    page = pymupdf.paper_rect("a4")
    area = pymupdf.Rect(48, 48, page.width - 48, page.height - 48)

    def page_rect(number, filled):
        if number >= 250:
            raise ValueError("PDF sayfa sınırı aşıldı.")
        return page, area, None

    with story.write_with_links(page_rect) as document:
        return document.tobytes(garbage=4, deflate=True)
