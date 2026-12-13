"""Reader/Extractor (Rol B). Yeni kaynakları okur, kaynağa bağlı Fact listesi çıkarır.

Akış (gerçek mod):
    1. state["sources"] içinden state["read_urls"]'te olmayan yeni kaynakları seç.
    2. Kaynak metinlerini ThreadPoolExecutor ile paralel indir (fetch_text).
    3. İndirilen kaynakları LLM_MAX_PARALLEL kadar paralel işçiyle işle:
       chunk(READER_CHUNK_SIZE, READER_CHUNK_OVERLAP) -> top_chunks(alt soru, k=READER_TOP_CHUNKS) -> structured().
    4. source_url ve sub_question_id alanlarını kod doldurur (model değil).
    5. Tekil kaynak hataları yakalanır (diğerleri kaybolmaz); okunamayan URL'ler de read_urls'e eklenir.
"""

from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher

from pydantic import BaseModel, Field

from config import settings
from graph.state import Fact, ResearchState, Source, SubQuestion
from llm.client import get_llm
from llm.prompts import render
from tools.embeddings import chunk, top_chunks
from tools.fetch import fetch_text

log = logging.getLogger(__name__)

SYSTEM = (
    "Sen titiz bir araştırma okuyucususun. Yalnızca verilen metin parçalarındaki "
    "doğrulanabilir bilgileri çıkarır, metinde olmayan hiçbir şeyi eklemezsin."
)

MAX_FACTS_PER_SOURCE = 5
MAX_FETCH_WORKERS = 6
MIN_QUOTE_CHARS = 6  # "the", "bir" gibi çok kısa tesadüfi eşleşmeleri elemek için

_WS = re.compile(r"\s+")
_NON_WORD = re.compile(r"[^\w\s]", re.UNICODE)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_PUNCT_TRANS = str.maketrans({
    "\u201c": '"',
    "\u201d": '"',
    "\u2018": "'",
    "\u2019": "'",
    "\u2013": "-",
    "\u2014": "-",
})

DEDUP_JACCARD_THRESHOLD = 0.75
DEDUP_SEQ_THRESHOLD = 0.85


# --------------------------------------------------------------------------- #
# LLM'in doldurduğu iç şema (source_url ve sub_question_id'yi kod doldurur)
# --------------------------------------------------------------------------- #


class ExtractedFact(BaseModel):
    claim: str = Field(description="Tek cümlelik somut Türkçe bulgu")
    quote: str = Field("", description="İddiayı destekleyen, kaynak metinden birebir kısa alıntı")
    confidence: float = Field(0.5, ge=0.0, le=1.0)


class ReaderOutput(BaseModel):
    facts: list[ExtractedFact] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# Ana node
# --------------------------------------------------------------------------- #


def run(state: ResearchState) -> dict:
    seen = set(state.get("read_urls", []))
    new_sources = [s for s in state.get("sources", []) if s.url not in seen]
    if not new_sources:
        return {"facts": [], "read_urls": []}

    if settings.is_mock:
        return _mock(new_sources)

    plan = state.get("plan")
    sq_map: dict[str, SubQuestion] = {
        sq.id: sq for sq in (plan.sub_questions if plan else [])
    }
    fallback_q = state.get("question", "")

    texts = _fetch_all(new_sources)
    items = [(source, text) for source, text in zip(new_sources, texts, strict=True) if text]
    facts = _extract_all(items, sq_map, fallback_q)
    facts = deduplicate_facts(facts, existing=state.get("facts", []))

    # Okunamayanlar dahil tüm yeni URL'ler eklenir; yoksa sonraki turda tekrar denenirler.
    return {"facts": facts, "read_urls": [s.url for s in new_sources]}


# --------------------------------------------------------------------------- #
# Yardımcılar
# --------------------------------------------------------------------------- #


def _safe_fetch(url: str) -> str:
    try:
        return fetch_text(url)
    except Exception as e:
        log.warning("Kaynak indirilemedi (%s: %s): %s", type(e).__name__, e, url)
        return ""


def _fetch_all(sources: list[Source]) -> list[str]:
    """Kaynakları paralel indirir ve girdi sırasını koruyarak metin listesi döndürür."""
    workers = min(MAX_FETCH_WORKERS, len(sources))
    if workers <= 1:
        return [_safe_fetch(s.url) for s in sources]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(_safe_fetch, [s.url for s in sources]))


def _norm_for_quote(text: str) -> str:
    """Alıntı karşılaştırması için metni sadeleştirir (boşluk, tırnak, tire, küçük harf, Türkçe İ)."""
    cleaned = (text or "").translate(_PUNCT_TRANS).strip(' "\'«»')
    return _WS.sub(" ", cleaned).lower().replace("\u0307", "")


def quote_in_text(quote: str, source_text: str) -> bool:
    """Alıntının kaynak metinde geçip geçmediğini doğrular (uydurma bulgulara karşı deterministik kontrol).

    Boş veya MIN_QUOTE_CHARS'tan kısa alıntılar reddedilir. Satır sonu, çoklu boşluk,
    büyük/küçük harf ve akıllı tırnak/tire farkları tolere edilir.
    """
    norm_quote = _norm_for_quote(quote)
    if len(norm_quote) < MIN_QUOTE_CHARS:
        return False
    norm_source = _norm_for_quote(source_text)
    return norm_quote in norm_source


def _norm_claim(text: str) -> str:
    """Bulgu metnini tekrar karşılaştırması için sadeleştirir (küçük harf, noktalama/boşluk temiz)."""
    lowered = (text or "").translate(_PUNCT_TRANS).lower().replace("\u0307", "")
    return _WS.sub(" ", _NON_WORD.sub(" ", lowered)).strip()


def _numbers(text: str) -> tuple[str, ...]:
    return tuple(_NUMBER.findall(text))


def _is_duplicate_fact(a: Fact, b: Fact) -> bool:
    """İki bulgunun aynı alt soru içinde aynı bilgiyi tekrarlayıp tekrarlamadığını belirler."""
    if a.sub_question_id != b.sub_question_id:
        return False
    na = _norm_claim(a.claim)
    nb = _norm_claim(b.claim)
    if not na or not nb:
        return False
    if na == nb:
        return True

    # Aynı kaynaktan birebir aynı alıntıyla çıkarılmış iki bulgu tekrardır
    if a.source_url == b.source_url:
        qa = _norm_for_quote(a.quote)
        qb = _norm_for_quote(b.quote)
        if len(qa) >= MIN_QUOTE_CHARS and qa == qb:
            return True

    # Farklı sayısal değerler içeren bulgular (örn. %42 vs %65) farklı bilgilerdir
    if _numbers(na) != _numbers(nb):
        return False

    ta, tb = set(na.split()), set(nb.split())
    if len(ta) >= 3 and len(tb) >= 3:
        jaccard = len(ta & tb) / len(ta | tb)
        if jaccard >= DEDUP_JACCARD_THRESHOLD:
            return True

    if min(len(na), len(nb)) >= 20:
        if SequenceMatcher(None, na, nb).ratio() >= DEDUP_SEQ_THRESHOLD:
            return True

    return False


def deduplicate_facts(new_facts: list[Fact], existing: list[Fact] | None = None) -> list[Fact]:
    """Tekrar eden bulguları ayıklar (hem yeni bulgular arasında hem önceki turlara karşı).

    Yeni bulgular kendi içinde çakışırsa daha yüksek confidence değerine sahip olan tutulur;
    önceki turlarda zaten state'e eklenmiş bir bulguyla çakışan yeni bulgu atlanır.
    """
    prior = list(existing or [])
    kept: list[Fact] = []
    dropped = 0

    for fact in new_facts:
        if any(_is_duplicate_fact(fact, old) for old in prior):
            dropped += 1
            continue
        dup_idx = next(
            (i for i, prev in enumerate(kept) if _is_duplicate_fact(fact, prev)),
            None,
        )
        if dup_idx is not None:
            dropped += 1
            if fact.confidence > kept[dup_idx].confidence:
                kept[dup_idx] = fact
            continue
        kept.append(fact)

    if dropped:
        log.info("%d tekrar eden bulgu ayıklandı", dropped)
    return kept


def _safe_extract(
    source: Source,
    text: str,
    sq: SubQuestion | None,
    fallback_question: str,
) -> list[Fact]:
    try:
        return _extract_from_source(source, text, sq, fallback_question)
    except Exception as e:  # tek bir kaynağın LLM/embedding hatası diğerlerini düşürmesin
        log.warning("Bulgu çıkarılamadı (%s: %s): %s", type(e).__name__, e, source.url)
        return []


def _extract_all(
    items: list[tuple[Source, str]],
    sq_map: dict[str, SubQuestion],
    fallback_question: str,
) -> list[Fact]:
    """İndirilen kaynaklardan bulgu çıkarır; LLM_MAX_PARALLEL > 1 ise paralel çalışır, sırayı korur."""
    if not items:
        return []
    workers = min(max(1, settings.llm_max_parallel), len(items))
    if workers <= 1:
        per_source = [
            _safe_extract(src, text, sq_map.get(src.sub_question_id), fallback_question)
            for src, text in items
        ]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            per_source = list(
                pool.map(
                    lambda pair: _safe_extract(
                        pair[0], pair[1], sq_map.get(pair[0].sub_question_id), fallback_question
                    ),
                    items,
                )
            )
    return [fact for batch in per_source for fact in batch]


def _extract_from_source(
    source: Source,
    text: str,
    sq: SubQuestion | None,
    fallback_question: str,
) -> list[Fact]:
    sub_question_text = sq.text if sq else fallback_question
    embed_query = f"{sq.text} — {sq.query_en}" if (sq and sq.query_en) else sub_question_text

    chunk_size = max(1, settings.reader_chunk_size)
    chunk_overlap = max(0, min(settings.reader_chunk_overlap, chunk_size - 1))
    chunks = chunk(text, size=chunk_size, overlap=chunk_overlap)
    if not chunks:
        return []
    selected = top_chunks(embed_query, chunks, k=max(1, settings.reader_top_chunks))
    joined = "\n\n---\n\n".join(selected)

    output = get_llm().structured(
        render(
            "reader",
            sub_question=sub_question_text,
            url=source.url,
            chunks=joined,
            max_facts=str(MAX_FACTS_PER_SOURCE),
        ),
        schema=ReaderOutput,
        system=SYSTEM,
    )

    facts: list[Fact] = []
    dropped = 0
    for item in output.facts:
        claim = item.claim.strip()
        if not claim:
            continue
        quote = item.quote.strip()
        if not quote_in_text(quote, text):
            dropped += 1
            continue
        candidate = Fact(
            claim=claim,
            source_url=source.url,
            quote=quote,
            sub_question_id=source.sub_question_id,
            confidence=item.confidence,
        )
        dup_idx = next(
            (i for i, prev in enumerate(facts) if _is_duplicate_fact(candidate, prev)),
            None,
        )
        if dup_idx is not None:
            if candidate.confidence > facts[dup_idx].confidence:
                facts[dup_idx] = candidate
            continue
        facts.append(candidate)
        if len(facts) >= MAX_FACTS_PER_SOURCE:
            break
    if dropped:
        log.info("%d bulgu kaynakta geçmeyen alıntı nedeniyle elendi: %s", dropped, source.url)
    return facts


def _mock(new_sources: list[Source]) -> dict:
    facts = [
        Fact(
            claim=f"{s.title} kaynağına göre örnek bir bulgu.",
            source_url=s.url,
            quote=s.snippet,
            sub_question_id=s.sub_question_id,
            confidence=0.5,
        )
        for s in new_sources
    ]
    return {"facts": facts, "read_urls": [s.url for s in new_sources]}
