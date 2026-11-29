"""Arama araçları. Hepsi ortak Source formatına dönüştürür.

Sahipler: web_search ve semantic_scholar_search (A), arxiv_search (B).

Sözleşme: her fonksiyon list[Source] döndürür, hata durumunda boş liste + log (akışı kırmaz).
"""

from graph.state import Source


def web_search(query: str, sub_question_id: str, k: int = 4) -> list[Source]:
    """Tavily ile arar; anahtar yoksa veya kota dolduysa DuckDuckGo (ddgs) yedeğine düşer."""
    raise NotImplementedError("Rol A")


def arxiv_search(query: str, sub_question_id: str, k: int = 3) -> list[Source]:
    raise NotImplementedError("Rol B")


def semantic_scholar_search(query: str, sub_question_id: str, k: int = 3) -> list[Source]:
    raise NotImplementedError("Rol A")
