"""Sayfa çekme ve temiz metin çıkarma (Rol B).

Sözleşme:
    fetch_text(url, timeout=15) -> str
    Başarısızsa (ağ hatası, HTTP hatası, boyut aşımı, desteklenmeyen tür, boş içerik)
    loglar ve "" döndürür; akışı kırmaz.
"""

from __future__ import annotations

import logging
from contextlib import nullcontext

import httpx

log = logging.getLogger(__name__)

MAX_BYTES = 5 * 1024 * 1024  # 5 MB üst sınır (büyük dosyalar belleği doldurmasın)
USER_AGENT = "Mozilla/5.0 (compatible; research-agent/0.1)"
_HTML_TYPES = ("text/html", "application/xhtml+xml")


def _media_type(content_type: str) -> str:
    return content_type.split(";", 1)[0].strip().lower()


def _short(err: Exception) -> str:
    return f"{type(err).__name__}: {err}"[:200]


def extract_html(html: str, url: str | None = None) -> str:
    """HTML içinden ana metni trafilatura ile çıkarır; çıkaramazsa '' döner."""
    if not html or not html.strip():
        return ""
    import trafilatura

    text = trafilatura.extract(
        html,
        url=url,
        include_comments=False,
        include_tables=True,
    )
    return (text or "").strip()


def _download(
    url: str,
    *,
    timeout: int,
    max_bytes: int,
    http: httpx.Client | None,
) -> tuple[bytes, str, str] | None:
    """URL'yi indirip (icerik_bytes, content_type, encoding) döndürür; hata/limit aşımında None."""
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.5",
    }
    ctx = (
        nullcontext(http)
        if http is not None
        else httpx.Client(timeout=timeout, follow_redirects=True, headers=headers)
    )
    with ctx as client:
        req_headers = headers if http is not None else None
        with client.stream("GET", url, headers=req_headers) as resp:
            resp.raise_for_status()

            declared = resp.headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > max_bytes:
                log.warning("Sayfa boyut sınırını aşıyor (%s bayt): %s", declared, url)
                return None

            buf = bytearray()
            for chunk in resp.iter_bytes():
                buf.extend(chunk)
                if len(buf) > max_bytes:
                    log.warning("Sayfa indirme sırasında boyut sınırını aştı (>%d bayt): %s", max_bytes, url)
                    return None

            content_type = resp.headers.get("content-type", "")
            encoding = resp.encoding or "utf-8"
            return bytes(buf), content_type, encoding


def fetch_text(
    url: str,
    timeout: int = 15,
    *,
    max_bytes: int = MAX_BYTES,
    http: httpx.Client | None = None,
) -> str:
    """URL'deki ana metni döndürür (HTML -> trafilatura). Başarısızsa ''."""
    url = (url or "").strip()
    if not url.startswith(("http://", "https://")):
        log.warning("Geçersiz URL atlandı: %r", url)
        return ""

    try:
        downloaded = _download(url, timeout=timeout, max_bytes=max_bytes, http=http)
    except Exception as e:
        log.warning("Sayfa indirilemedi (%s): %s", _short(e), url)
        return ""

    if downloaded is None:
        return ""

    raw, content_type, encoding = downloaded
    media = _media_type(content_type)

    if media == "text/plain":
        return raw.decode(encoding, errors="replace").strip()

    if media and media not in _HTML_TYPES:
        log.info("Desteklenmeyen içerik türü (%s): %s", media, url)
        return ""

    html = raw.decode(encoding, errors="replace")
    try:
        return extract_html(html, url=url)
    except Exception as e:
        log.warning("HTML temizlenemedi (%s): %s", _short(e), url)
        return ""
