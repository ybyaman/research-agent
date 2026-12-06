"""Searcher (Rol A). Tek bir alt soru için kaynak bulur; her alt soru için paralel çağrılır.

Girdi state değil SearchTask'tir: {"question", "sub_question"}.

Gerçek modda kaynak karışımı SOURCES_PER_QUESTION kadardır: yarısı akademik (Semantic Scholar
ve arXiv, sırayla), kalanı web. Akademik kaynak az gelirse boşluk web sonuçlarıyla doldurulur.
Sorgu olarak sq.search_query kullanılır (query_en doluysa İngilizce sorgu, değilse Türkçe alt soru).
Okunamayacak adresler (video, sosyal medya vb.) is_readable ile, reklam adresleri is_ad_url ile
(önbellekteki eski sonuçlar için de) elenir, aynı adres iki kez alınmaz.
Arama fonksiyonları hata durumunda boş liste döndürür; bir sağlayıcının düşmesi akışı kırmaz.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from itertools import chain, zip_longest

from config import settings
from graph.state import SearchTask, Source, normalize_url
from tools.fetch import is_readable
from tools.search import arxiv_search, is_ad_url, semantic_scholar_search, web_search


def run(task: SearchTask) -> dict:
    if settings.is_mock:
        return {"sources": _mock(task)}
    return {"sources": search(task["sub_question"].search_query, task["sub_question"].id)}


def search(query: str, sub_question_id: str, total: int | None = None) -> list[Source]:
    """Web ve akademik aramaları paralel çalıştırır, karışımı kurar."""
    total = settings.sources_per_question if total is None else total
    if total <= 0:
        return []
    academic_k = total // 2

    with ThreadPoolExecutor(max_workers=3) as pool:
        web = pool.submit(web_search, query, sub_question_id, total)
        s2 = pool.submit(semantic_scholar_search, query, sub_question_id, academic_k) if academic_k else None
        ax = pool.submit(arxiv_search, query, sub_question_id, academic_k) if academic_k else None
        web_hits = web.result()
        s2_hits = s2.result() if s2 else []
        ax_hits = ax.result() if ax else []

    seen: set[str] = set()
    academic = _take(_interleave(s2_hits, ax_hits), academic_k, seen)
    web_part = _take(web_hits, total - len(academic), seen)
    return web_part + academic


def _interleave(a: list[Source], b: list[Source]) -> list[Source]:
    return [s for s in chain.from_iterable(zip_longest(a, b)) if s is not None]


def _take(sources: list[Source], k: int, seen: set[str]) -> list[Source]:
    """Okunabilir ve daha önce alınmamış ilk k kaynağı seçer; seçilenleri seen'e ekler."""
    picked: list[Source] = []
    for s in sources:
        if len(picked) >= k:
            break
        key = normalize_url(s.url)
        if key in seen or not is_readable(s.url) or is_ad_url(s.url):
            continue
        seen.add(key)
        picked.append(s)
    return picked


def _mock(task: SearchTask) -> list[Source]:
    sq = task["sub_question"]
    query = sq.search_query
    return [
        Source(
            url=f"https://example.com/{sq.id}/{n}",
            title=f"Örnek kaynak {n} — {sq.text[:40]}",
            snippet=f"'{query}' sorgusu için örnek özet {n}.",
            kind="web",
            sub_question_id=sq.id,
        )
        for n in range(1, min(2, settings.sources_per_question) + 1)
    ]
