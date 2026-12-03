"""Searcher (Rol A). Tek bir alt soru için kaynak bulur; her alt soru için paralel çağrılır.

Girdi state değil SearchTask'tir: {"question", "sub_question"}.
TODO(A): tools/search.py'deki gerçek aramaları kullan (Tavily -> DDG yedeği, Semantic Scholar;
B'nin arxiv_search'ü ve okunabilirlik filtresi). Sorgu olarak sq.search_query kullanılır
(query_en doluysa İngilizce sorgu, değilse Türkçe alt soru).
"""

from config import settings
from graph.state import SearchTask, Source


def run(task: SearchTask) -> dict:
    sq = task["sub_question"]
    query = sq.search_query
    sources = [
        Source(
            url=f"https://example.com/{sq.id}/{n}",
            title=f"Örnek kaynak {n} — {sq.text[:40]}",
            snippet=f"'{query}' sorgusu için örnek özet {n}.",
            kind="web",
            sub_question_id=sq.id,
        )
        for n in range(1, min(2, settings.sources_per_question) + 1)
    ]
    return {"sources": sources}
