"""Sayfa çekme ve temiz metin çıkarma (Rol B).

Sözleşme:
    fetch_text(url, timeout=15) -> str
    Başarısızsa (ağ hatası, HTTP hatası, boyut aşımı, desteklenmeyen tür, boş içerik)
    loglar ve "" döndürür; akışı kırmaz.
"""

from __future__ import annotations

import logging
from contextlib import nullcontext
from urllib.parse import urlsplit

import httpx

from tools import fetch_cache

log = logging.getLogger(__name__)

MAX_BYTES = 10 * 1024 * 1024  # 10 MB üst sınır (akademik PDF'ler dahil)
USER_AGENT = "Mozilla/5.0 (compatible; research-agent/0.1)"
_HTML_TYPES = ("text/html", "application/xhtml+xml")
_PDF_TYPES = ("application/pdf", "application/x-pdf")

# Video, sosyal medya, giriş/ödeme duvarlı ve bot korumalı alan adları (alt alan adlarıyla elenir).
# Gerçek kaynak taramalarında 403 / 0 karakter dönen alan adları dahil edilmiştir.
UNREADABLE_DOMAINS: frozenset[str] = frozenset({
    # Video / ses
    "youtube.com",
    "youtu.be",
    "vimeo.com",
    "tiktok.com",
    "twitch.tv",
    "dailymotion.com",
    "spotify.com",
    "soundcloud.com",
    # Sosyal medya / login wall
    "instagram.com",
    "facebook.com",
    "fb.com",
    "x.com",
    "twitter.com",
    "linkedin.com",
    "pinterest.com",
    "threads.net",
    "snapchat.com",
    "reddit.com",
    "quora.com",
    # Akademik bot-block / paywall / login wall
    "sciencedirect.com",
    "researchgate.net",
    "academia.edu",
    "computer.org",
    "ieeexplore.ieee.org",
    "dl.acm.org",
    "jstor.org",
    "onlinelibrary.wiley.com",
    "tandfonline.com",
    # Belge görüntüleyici / kurs SPA / e-ticaret
    "slideshare.net",
    "scribd.com",
    "udemy.com",
    "coursera.org",
    "btkakademi.gov.tr",
    "amazon.com",
    "amazon.com.tr",
    "trendyol.com",
    "hepsiburada.com",
})

UNREADABLE_EXTENSIONS: frozenset[str] = frozenset({
    # Görsel
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".ico", ".bmp",
    # Video / ses
    ".mp4", ".mkv", ".avi", ".mov", ".webm", ".mp3", ".wav", ".ogg", ".flac",
    # Arşiv / binary
    ".zip", ".tar", ".gz", ".rar", ".7z", ".exe", ".dmg", ".apk", ".iso", ".bin",
    # Ofis / sunum / e-kitap / font (fetch_text yalnızca HTML, PDF ve text/plain işler)
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods", ".odp", ".epub",
    ".woff", ".woff2", ".ttf", ".eot",
})


def is_readable(url: str) -> bool:
    """URL'nin metin çıkarılabilir bir kaynak olup olmadığını hızlıca (ağa çıkmadan) kontrol eder.

    Searcher (A) kaynak listesini filtrelerken ve fetch_text (B) indirme öncesinde kullanır.
    """
    raw = (url or "").strip()
    if not raw:
        return False
    parts = urlsplit(raw)
    if parts.scheme.lower() not in ("http", "https"):
        return False
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        return False
    if any(host == d or host.endswith("." + d) for d in UNREADABLE_DOMAINS):
        return False
    path = parts.path.lower()
    if any(path.endswith(ext) for ext in UNREADABLE_EXTENSIONS):
        return False
    return True


def _media_type(content_type: str) -> str:
    return content_type.split(";", 1)[0].strip().lower()


def _is_pdf(media: str, raw: bytes) -> bool:
    return media in _PDF_TYPES or raw.startswith(b"%PDF-")


def _short(err: Exception) -> str:
    return f"{type(err).__name__}: {err}"[:200]


def extract_html(html: str | bytes, url: str | None = None) -> str:
    """HTML içinden ana metni trafilatura ile çıkarır; çıkaramazsa '' döner.

    Ham bayt (bytes) verildiğinde trafilatura karakter kodlamasını kendisi algılar;
    charset başlığı eksik olan Türkçe (windows-1254) sayfalarda karakterler korunur.
    """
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
        "Accept": "text/html,application/xhtml+xml,application/pdf;q=0.9,text/plain;q=0.8,*/*;q=0.5",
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


def _extract_downloaded(url: str, raw: bytes, content_type: str, encoding: str) -> str:
    media = _media_type(content_type)

    if _is_pdf(media, raw):
        from tools.pdf import pdf_to_text

        return pdf_to_text(raw)

    if media == "text/plain":
        return raw.decode(encoding, errors="replace").strip()

    if media and media not in _HTML_TYPES:
        log.info("Desteklenmeyen içerik türü (%s): %s", media, url)
        return ""

    try:
        return extract_html(raw, url=url)
    except Exception as e:
        log.warning("HTML temizlenemedi (%s): %s", _short(e), url)
        return ""


def fetch_text(
    url: str,
    timeout: int = 15,
    *,
    max_bytes: int = MAX_BYTES,
    http: httpx.Client | None = None,
) -> str:
    """URL'deki ana metni döndürür (HTML -> trafilatura, PDF -> tools.pdf). Başarısızsa ''."""
    url = (url or "").strip()
    if not is_readable(url):
        log.info("Okunamayan veya geçersiz URL atlandı: %r", url)
        return ""

    cache_mode = fetch_cache.mode()
    if cache_mode != "off":
        max_age = (
            None if cache_mode == "offline" else fetch_cache.settings.fetch_cache_ttl_hours * 3600
        )
        try:
            hit = fetch_cache.get(url, max_age=max_age)
        except Exception as e:
            log.warning("Sayfa önbelleği okunamadı (%s): %s", _short(e), url)
            hit = None
        if hit is not None:
            log.info("Önbellekten sayfa: %s", url)
            return hit
        if cache_mode == "offline":
            log.warning("Offline mod, sayfa önbellekte yok: %s", url)
            return ""

    try:
        downloaded = _download(url, timeout=timeout, max_bytes=max_bytes, http=http)
    except Exception as e:
        log.warning("Sayfa indirilemedi (%s): %s", _short(e), url)
        return ""

    if downloaded is None:
        return ""

    raw, content_type, encoding = downloaded
    text = _extract_downloaded(url, raw, content_type, encoding)

    if text and cache_mode != "off":
        try:
            fetch_cache.put(url, text)
        except Exception as e:
            log.warning("Sayfa önbelleğe yazılamadı (%s): %s", _short(e), url)

    return text
