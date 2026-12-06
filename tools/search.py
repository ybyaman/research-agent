"""Arama araçları. Hepsi ortak Source formatına dönüştürür.

Sahipler: web_search ve semantic_scholar_search (A), arxiv_search (B).

Sözleşme: her fonksiyon list[Source] döndürür, hata durumunda boş liste + log (akışı kırmaz).
Sonuçlar tools.cache ile önbelleğe alınır (SEARCH_CACHE).
Dış kütüphaneler (tavily, ddgs) fonksiyon içinde import edilir: `search` paketi kurulu
olmasa da modül yüklenir, testler de sağlayıcıları taklit ederek ağsız çalışır.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Iterable
from urllib.parse import urlsplit

import httpx

from config import settings
from graph.state import Source, normalize_url
from tools.cache import cached

log = logging.getLogger(__name__)

MAX_SNIPPET_CHARS = 500
# Sağlayıcıdan k'nın iki katı (en fazla bu kadar) istenir: geçersiz URL'ler ve tekrarlar
# elendikten sonra elde yine k sonuç kalsın.
MAX_FETCH = 20
_WS = re.compile(r"\s+")


# --------------------------------------------------------------------------- #
# Sağlayıcılar: ham sonuç listesi döndürür, hatayı yukarı fırlatır
# --------------------------------------------------------------------------- #


def _tavily_search(query: str, k: int, api_key: str) -> list[dict]:
    """Tavily sonuçları: [{"url", "title", "content", ...}]. Kota/anahtar hatasında fırlatır."""
    from tavily import TavilyClient

    response = TavilyClient(api_key=api_key).search(query, max_results=k, search_depth="basic")
    return list(response.get("results") or [])


DDG_BACKENDS = ("auto", "bing")  # "auto" bazı sorgularda "No results found" fırlatıyor


def _ddg_search(query: str, k: int) -> list[dict]:
    """ddgs sonuçları: [{"href", "title", "body"}]. Anahtar gerektirmez.

    Arka uçları sırayla dener; ilk boş olmayan sonucu döner. Hepsi hata verirse son hatayı
    fırlatır, hata yok ama sonuç da yoksa boş liste döner.
    """
    from ddgs import DDGS

    errors: list[Exception] = []
    for backend in DDG_BACKENDS:
        try:
            hits = list(DDGS().text(query, max_results=k, backend=backend) or [])
        except Exception as e:
            log.info("ddgs %s arka ucu başarısız (%s)", backend, _short(e))
            errors.append(e)
            continue
        if hits:
            return hits
    if len(errors) == len(DDG_BACKENDS):
        raise errors[-1]
    return []


S2_URL = "https://api.semanticscholar.org/graph/v1/paper/search"
S2_FIELDS = "title,abstract,url,year,authors,externalIds,openAccessPdf,tldr,citationCount"
S2_RETRIES = 3  # 429'da kaç kez daha denenir (anahtarla bile sık 429 dönüyor; beklemeler 1.5, 3, 6 sn)
S2_BACKOFF = 1.5  # saniye; her denemede ikiye katlanır
S2_MIN_INTERVAL = 1.1  # saniye; anahtarlı kullanımda izin verilen hız saniyede 1 istek

_s2_lock = threading.Lock()
_s2_last = 0.0


class RateLimited(RuntimeError):
    """Sağlayıcı 429 döndü: biraz bekleyip yeniden denemeye değer."""


def _s2_wait_turn() -> None:
    """Süreç genelinde istekleri S2_MIN_INTERVAL aralıkla sıraya koyar.

    Searcher'lar paralel thread'lerde çalışır; sınır olmasa aynı anda giden istekler
    birbirini 429'a düşürür.
    """
    global _s2_last
    with _s2_lock:
        wait = _s2_last + S2_MIN_INTERVAL - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _s2_last = time.monotonic()


def _s2_search(query: str, k: int, api_key: str) -> list[dict]:
    """Semantic Scholar makale araması. 429'da RateLimited, diğer hatalarda httpx hatası fırlatır."""
    headers = {"x-api-key": api_key} if api_key else {}
    _s2_wait_turn()
    resp = httpx.get(S2_URL, params={"query": query, "limit": k, "fields": S2_FIELDS},
                     headers=headers, timeout=20)
    if resp.status_code == 429:
        raise RateLimited("Semantic Scholar 429")
    resp.raise_for_status()
    return list(resp.json().get("data") or [])


ARXIV_MIN_INTERVAL = 3.0  # saniye; arXiv API kuralı en fazla 3 saniyede 1 istek

_arxiv_lock = threading.Lock()
_arxiv_last = 0.0


def _arxiv_wait_turn() -> None:
    """Süreç genelinde arXiv isteklerini ARXIV_MIN_INTERVAL aralıkla sıraya koyar.

    Searcher'lar paralel thread'lerde çalışır; süreç geneli kilit olmasa ayrı Client'lar
    aynı anda istek atıp arXiv'in 3 saniye kuralını ihlal eder.
    """
    global _arxiv_last
    with _arxiv_lock:
        wait = _arxiv_last + ARXIV_MIN_INTERVAL - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _arxiv_last = time.monotonic()


def _arxiv_search(query: str, k: int) -> list[dict]:
    """arXiv API araması (arxiv paketi). Hata durumunda istisna fırlatır."""
    import arxiv

    _arxiv_wait_turn()
    client = arxiv.Client(page_size=k, delay_seconds=ARXIV_MIN_INTERVAL, num_retries=2)
    query_obj = arxiv.Search(query=query, max_results=k, sort_by=arxiv.SortCriterion.Relevance)
    entries: list[dict] = []
    for res in client.results(query_obj):
        short_id = res.get_short_id() if hasattr(res, "get_short_id") else ""
        published = getattr(res, "published", None)
        entries.append(
            {
                "id": short_id or getattr(res, "entry_id", ""),
                "title": getattr(res, "title", ""),
                "summary": getattr(res, "summary", ""),
                "year": getattr(published, "year", None),
                "authors": [getattr(a, "name", "") for a in (getattr(res, "authors", None) or [])],
            }
        )
    return entries


# --------------------------------------------------------------------------- #
# Ortak dönüşüm
# --------------------------------------------------------------------------- #


# Arama motorlarının reklam/tıklama izleme adresleri: (alan adı, yol öneki).
# ddgs'nin bing arka ucu bazen sponsorlu sonucu bing.com/aclick adresiyle döndürüyor.
AD_URL_PATTERNS: tuple[tuple[str, str], ...] = (
    ("bing.com", "/aclick"),
    ("duckduckgo.com", "/y.js"),
    ("google.com", "/aclk"),
    ("googleadservices.com", ""),
    ("doubleclick.net", ""),
)


def is_ad_url(url: str) -> bool:
    """Arama motoru reklam veya tıklama izleme adresi mi (ağa çıkmadan)."""
    parts = urlsplit((url or "").strip())
    host = (parts.hostname or "").lower().rstrip(".")
    path = parts.path.lower()
    return any(
        (host == domain or host.endswith("." + domain)) and path.startswith(prefix)
        for domain, prefix in AD_URL_PATTERNS
    )


def _clean(text: object, limit: int) -> str:
    text = _WS.sub(" ", str(text or "")).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _to_sources(
    hits: Iterable[dict], sub_question_id: str, k: int, *, url_key: str, text_key: str
) -> list[Source]:
    """Ham sonuçları Source'a çevirir: geçersiz URL'leri ve tekrarları atar, en fazla k tane."""
    sources: list[Source] = []
    seen: set[str] = set()
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        url = str(hit.get(url_key) or "").strip()
        if not url.startswith(("http://", "https://")) or is_ad_url(url):
            continue
        key = normalize_url(url)
        if key in seen:
            continue
        seen.add(key)
        sources.append(
            Source(
                url=url,
                title=_clean(hit.get("title"), 200) or url,
                snippet=_clean(hit.get(text_key), MAX_SNIPPET_CHARS),
                kind="web",
                sub_question_id=sub_question_id,
            )
        )
        if len(sources) >= k:
            break
    return sources


def _paper_url(paper: dict) -> str:
    """Okunabilir en iyi adres: arXiv özeti > açık erişimli PDF > DOI > Semantic Scholar sayfası.

    arXiv adresi arxiv_search'ün ürettiğiyle aynıdır; böylece iki araçtan gelen aynı makale
    merge_sources'ta tekilleşir. Semantic Scholar sayfası JavaScript ile çizildiği için en sonda.
    """
    ids = paper.get("externalIds") or {}
    if ids.get("ArXiv"):
        return f"https://arxiv.org/abs/{ids['ArXiv']}"
    pdf = str((paper.get("openAccessPdf") or {}).get("url") or "").strip()
    if pdf.startswith(("http://", "https://")):
        return pdf
    if ids.get("DOI"):
        return f"https://doi.org/{ids['DOI']}"
    return str(paper.get("url") or "").strip()


def _paper_meta(paper: dict) -> str:
    """Özetin başına eklenen kısa künye: "2020 · Lewis vd. · 22022 atıf"."""
    parts = []
    if paper.get("year"):
        parts.append(str(paper["year"]))
    authors = [a.get("name") for a in paper.get("authors") or [] if isinstance(a, dict) and a.get("name")]
    if authors:
        parts.append(authors[0] + (" vd." if len(authors) > 1 else ""))
    if isinstance(paper.get("citationCount"), int):
        parts.append(f"{paper['citationCount']} atıf")
    return " · ".join(parts)


def _with_meta(meta: str, body: str) -> str:
    """Künye ile özeti birleştirir; künye "vd." gibi noktayla bitiyorsa ikinci nokta eklemez."""
    if not (meta and body):
        return meta or body
    return f"{meta}{' ' if meta.endswith('.') else '. '}{body}"


def _papers_to_sources(papers: Iterable[dict], sub_question_id: str, k: int) -> list[Source]:
    """Makaleleri Source'a çevirir. Özeti olanlar öne alınır (Reader'a daha çok malzeme)."""
    candidates: list[tuple[bool, Source]] = []
    seen: set[str] = set()
    for paper in papers:
        if not isinstance(paper, dict):
            continue
        title = _clean(paper.get("title"), 200)
        url = _paper_url(paper)
        if not title or not url.startswith(("http://", "https://")):
            continue
        key = normalize_url(url)
        if key in seen:
            continue
        seen.add(key)
        abstract = _clean(paper.get("abstract"), 10_000)
        tldr = _clean((paper.get("tldr") or {}).get("text"), 10_000)
        meta = _paper_meta(paper)
        body = abstract or tldr
        snippet = _clean(_with_meta(meta, body), MAX_SNIPPET_CHARS)
        candidates.append((bool(abstract or tldr), Source(
            url=url, title=title, snippet=snippet, kind="semantic_scholar",
            sub_question_id=sub_question_id,
        )))
    candidates.sort(key=lambda c: not c[0])  # stabil: kendi aralarında alaka sırası korunur
    return [src for _, src in candidates[:k]]


_ARXIV_VERSION = re.compile(r"v\d+$", re.IGNORECASE)


def _arxiv_abs_url(raw_id: str) -> str:
    """arXiv kimliğini ya da bağlantısını https://arxiv.org/abs/<versiyonsuz_id> biçimine indirger.

    Semantic Scholar'ın ürettiği arXiv adresiyle birebir aynı olduğu için merge_sources'ta tekilleşir.
    """
    text = str(raw_id or "").strip()
    if not text:
        return ""
    for marker in ("/abs/", "/pdf/"):
        if marker in text:
            text = text.split(marker, 1)[1]
            break
    text = text.split("?", 1)[0].split("#", 1)[0].strip("/")
    if text.lower().endswith(".pdf"):
        text = text[:-4]
    text = _ARXIV_VERSION.sub("", text).strip()
    return f"https://arxiv.org/abs/{text}" if text else ""


def _arxiv_meta(entry: dict) -> str:
    """Özetin başına eklenen kısa künye: "2020 · Patrick Lewis vd."."""
    parts: list[str] = []
    if entry.get("year"):
        parts.append(str(entry["year"]))
    authors = [str(a).strip() for a in (entry.get("authors") or []) if str(a).strip()]
    if authors:
        parts.append(authors[0] + (" vd." if len(authors) > 1 else ""))
    return " · ".join(parts)


def _arxiv_to_sources(entries: Iterable[dict], sub_question_id: str, k: int) -> list[Source]:
    """Ham arXiv kayıtlarını Source listesine çevirir (tekrarsız, en fazla k adet)."""
    sources: list[Source] = []
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        title = _clean(entry.get("title"), 200)
        url = _arxiv_abs_url(entry.get("id") or entry.get("entry_id") or "")
        if not title or not url:
            continue
        key = normalize_url(url)
        if key in seen:
            continue
        seen.add(key)
        meta = _arxiv_meta(entry)
        summary = _clean(entry.get("summary"), 10_000)
        snippet = _clean(_with_meta(meta, summary), MAX_SNIPPET_CHARS)
        sources.append(
            Source(
                url=url,
                title=title,
                snippet=snippet,
                kind="arxiv",
                sub_question_id=sub_question_id,
            )
        )
        if len(sources) >= k:
            break
    return sources


def _short(err: Exception) -> str:
    return f"{type(err).__name__}: {err}"[:200]


# --------------------------------------------------------------------------- #
# Genel arayüz
# --------------------------------------------------------------------------- #


@cached("web")
def web_search(query: str, sub_question_id: str, k: int = 4) -> list[Source]:
    """Tavily ile arar; anahtar yoksa, hata verirse (ör. 429 kota) ya da sonuç dönmezse
    DuckDuckGo (ddgs) yedeğine düşer. İkisi de başarısızsa boş liste döner."""
    query = _WS.sub(" ", query or "").strip()
    if not query or k <= 0:
        return []

    fetch = min(2 * k, max(k, MAX_FETCH))

    if settings.tavily_api_key:
        try:
            hits = _tavily_search(query, fetch, settings.tavily_api_key)
            sources = _to_sources(hits, sub_question_id, k, url_key="url", text_key="content")
            if sources:
                return sources
            log.info("Tavily sonuç döndürmedi, DuckDuckGo'ya geçiliyor: %r", query)
        except Exception as e:  # kota, ağ, anahtar: hepsinde yedeğe düş
            log.warning("Tavily başarısız (%s), DuckDuckGo'ya geçiliyor", _short(e))

    try:
        hits = _ddg_search(query, fetch)
        return _to_sources(hits, sub_question_id, k, url_key="href", text_key="body")
    except Exception as e:
        log.warning("DuckDuckGo başarısız (%s), kaynak yok: %r", _short(e), query)
        return []


@cached("arxiv")
def arxiv_search(query: str, sub_question_id: str, k: int = 3) -> list[Source]:
    """arXiv'de makale arar; https://arxiv.org/abs/<id> adresleriyle Source listesi döner.

    Hata durumunda boş liste döner ve loglar (akışı kırmaz).
    """
    query = _WS.sub(" ", query or "").strip()
    if not query or k <= 0:
        return []
    limit = min(2 * k, 20)  # versiyon/boş başlık elemesinden sonra k kaynak kalabilsin
    try:
        entries = _arxiv_search(query, limit)
        sources = _arxiv_to_sources(entries, sub_question_id, k)
        if not sources:
            log.info("arXiv sonuç döndürmedi: %r", query)
        return sources
    except Exception as e:
        log.warning("arXiv araması başarısız (%s), kaynak yok: %r", _short(e), query)
        return []


@cached("semantic_scholar")
def semantic_scholar_search(query: str, sub_question_id: str, k: int = 3) -> list[Source]:
    """Semantic Scholar'da makale arar. 429'da üstel beklemeyle S2_RETRIES kez daha dener;
    yine olmazsa ya da başka bir hata olursa boş liste döner.

    Sorgu İngilizce olmalı: arama dizini İngilizce, Türkçe sorgu çoğunlukla boş döner.
    """
    query = _WS.sub(" ", query or "").strip()
    if not query or k <= 0:
        return []
    limit = min(2 * k, 100)  # özetsizler elenebilsin diye biraz fazla iste
    for attempt in range(S2_RETRIES + 1):
        try:
            papers = _s2_search(query, limit, settings.semantic_scholar_api_key)
            sources = _papers_to_sources(papers, sub_question_id, k)
            if not sources:
                log.info("Semantic Scholar sonuç döndürmedi: %r", query)
            return sources
        except RateLimited:
            if attempt == S2_RETRIES:
                log.warning("Semantic Scholar hız sınırı aşıldı, kaynak yok: %r", query)
                return []
            wait = S2_BACKOFF * 2**attempt
            log.info("Semantic Scholar 429, %.1fs sonra tekrar denenecek", wait)
            time.sleep(wait)
        except Exception as e:
            log.warning("Semantic Scholar başarısız (%s), kaynak yok: %r", _short(e), query)
            return []
    return []
