"""Arama araçları. Hepsi ortak Source formatına dönüştürür.

Sahipler: web_search ve semantic_scholar_search (A), arxiv_search (B).

Sözleşme: her fonksiyon list[Source] döndürür, hata durumunda boş liste + log (akışı kırmaz).
Dış kütüphaneler (tavily, ddgs) fonksiyon içinde import edilir: `search` paketi kurulu
olmasa da modül yüklenir, testler de sağlayıcıları taklit ederek ağsız çalışır.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable

from config import settings
from graph.state import Source, normalize_url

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


def _ddg_search(query: str, k: int) -> list[dict]:
    """DuckDuckGo sonuçları: [{"href", "title", "body"}]. Anahtar gerektirmez."""
    from ddgs import DDGS

    return list(DDGS().text(query, max_results=k) or [])


# --------------------------------------------------------------------------- #
# Ortak dönüşüm
# --------------------------------------------------------------------------- #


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
        if not url.startswith(("http://", "https://")):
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


def _short(err: Exception) -> str:
    return f"{type(err).__name__}: {err}"[:200]


# --------------------------------------------------------------------------- #
# Genel arayüz
# --------------------------------------------------------------------------- #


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


def arxiv_search(query: str, sub_question_id: str, k: int = 3) -> list[Source]:
    raise NotImplementedError("Rol B")


def semantic_scholar_search(query: str, sub_question_id: str, k: int = 3) -> list[Source]:
    raise NotImplementedError("Rol A")
