import dataclasses
import threading
import time

import pytest

from agents import reader
from agents.reader import ExtractedFact, ReaderOutput
from config import settings
from graph.state import Fact, Plan, Source, SubQuestion
from llm.client import LLMError
from tools import embeddings


class FakeLLM:
    """Ağsız ve Ollama'sız testler için sahte LLM istemcisi (structured + embed)."""

    def __init__(self, responses: dict[str, ReaderOutput | Exception] | ReaderOutput | Exception):
        self.responses = responses
        self.prompts: list[str] = []
        self.schemas: list[type] = []
        self.embed_calls: list[list[str]] = []

    def structured(self, prompt: str, schema: type, system: str = ""):
        self.prompts.append(prompt)
        self.schemas.append(schema)
        if isinstance(self.responses, dict):
            for key, val in self.responses.items():
                if key in prompt:
                    if isinstance(val, Exception):
                        raise val
                    return val
            return ReaderOutput()
        if isinstance(self.responses, Exception):
            raise self.responses
        return self.responses

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.embed_calls.append(list(texts))
        # "ANAHTAR" geçen parçaları sorguya en yakın vektöre koy (deterministik sıralama)
        out: list[list[float]] = []
        for i, t in enumerate(texts):
            if i == 0:
                out.append([1.0, 0.0])
            elif "ANAHTAR" in t:
                out.append([0.99, 0.01])
            else:
                out.append([0.0, 1.0])
        return out


@pytest.fixture
def real_mode(monkeypatch):
    monkeypatch.setattr(reader, "settings", dataclasses.replace(settings, llm_mode="real"))


def _use_llm(monkeypatch, responses) -> FakeLLM:
    fake = FakeLLM(responses)
    monkeypatch.setattr(reader, "get_llm", lambda: fake)
    monkeypatch.setattr(embeddings, "get_llm", lambda: fake)
    return fake


def _source(url: str, sq_id: str = "r1q1", title: str = "Başlık", snippet: str = "Özet") -> Source:
    return Source(url=url, title=title, snippet=snippet, kind="web", sub_question_id=sq_id)


def _state(sources: list[Source], read_urls: list[str] | None = None) -> dict:
    plan = Plan(
        sub_questions=[
            SubQuestion(id="r1q1", text="RAG maliyeti nedir?", query_en="RAG cost"),
            SubQuestion(id="r1q2", text="RAG doğruluğu nasıl?", query_en="RAG accuracy"),
        ]
    )
    return {
        "question": "RAG kullanmalı mıyım?",
        "round": 1,
        "plan": plan,
        "sources": sources,
        "read_urls": read_urls or [],
    }


def test_mock_mode_skips_fetch_and_llm(monkeypatch):
    monkeypatch.setattr(reader, "settings", dataclasses.replace(settings, llm_mode="mock"))
    monkeypatch.setattr(reader, "fetch_text", lambda url: (_ for _ in ()).throw(AssertionError("ağa çıkılmamalı")))

    out = reader.run(_state([_source("https://a.com/1")]))
    assert len(out["facts"]) == 1
    assert out["facts"][0].source_url == "https://a.com/1"
    assert out["read_urls"] == ["https://a.com/1"]


def test_no_new_sources_returns_empty_without_calls(real_mode, monkeypatch):
    fake = _use_llm(monkeypatch, ReaderOutput())
    monkeypatch.setattr(reader, "fetch_text", lambda url: (_ for _ in ()).throw(AssertionError("çağrılmamalı")))

    out = reader.run(_state([_source("https://a.com/1")], read_urls=["https://a.com/1"]))
    assert out == {"facts": [], "read_urls": []}
    assert fake.prompts == []


def test_real_mode_extracts_facts_and_sets_metadata_in_code(real_mode, monkeypatch):
    fake = _use_llm(
        monkeypatch,
        ReaderOutput(
            facts=[
                ExtractedFact(
                    claim="RAG küçük modellerde doğruluğu yüzde 42 artırır.",
                    quote="RAG improves accuracy by 42% on small models.",
                    confidence=0.9,
                )
            ]
        ),
    )
    monkeypatch.setattr(
        reader,
        "fetch_text",
        lambda url: "RAG improves accuracy by 42% on small models. Extra details here.",
    )

    out = reader.run(_state([_source("https://arxiv.org/abs/2005.11401", sq_id="r1q2")]))

    assert out["read_urls"] == ["https://arxiv.org/abs/2005.11401"]
    assert len(out["facts"]) == 1
    fact = out["facts"][0]
    assert fact.claim == "RAG küçük modellerde doğruluğu yüzde 42 artırır."
    assert fact.quote == "RAG improves accuracy by 42% on small models."
    assert fact.source_url == "https://arxiv.org/abs/2005.11401"
    assert fact.sub_question_id == "r1q2"
    assert fact.confidence == 0.9
    assert fake.schemas == [ReaderOutput]
    assert "RAG doğruluğu nasıl?" in fake.prompts[0]
    assert "https://arxiv.org/abs/2005.11401" in fake.prompts[0]


def test_unreadable_url_still_marked_as_read_without_llm_call(real_mode, monkeypatch):
    fake = _use_llm(monkeypatch, ReaderOutput())
    monkeypatch.setattr(reader, "fetch_text", lambda url: "")

    out = reader.run(_state([_source("https://bos.com/sayfa")]))
    assert out == {"facts": [], "read_urls": ["https://bos.com/sayfa"]}
    assert fake.prompts == []


def test_single_source_fetch_or_llm_error_does_not_drop_others(real_mode, monkeypatch):
    def fake_fetch(url: str) -> str:
        if "bozuk-ag" in url:
            raise RuntimeError("bağlantı koptu")
        return f"İçerik: {url}"

    fake = _use_llm(
        monkeypatch,
        {
            "bozuk-llm": LLMError("Ollama 500"),
            "saglam": ReaderOutput(
                facts=[ExtractedFact(claim="Sağlam bulgu.", quote="İçerik: https://saglam.com", confidence=0.8)]
            ),
        },
    )
    monkeypatch.setattr(reader, "fetch_text", fake_fetch)

    sources = [
        _source("https://bozuk-ag.com/1"),
        _source("https://bozuk-llm.com/2"),
        _source("https://saglam.com/3"),
    ]
    out = reader.run(_state(sources))

    assert [f.source_url for f in out["facts"]] == ["https://saglam.com/3"]
    assert out["read_urls"] == [s.url for s in sources]
    assert len(fake.prompts) == 2  # bozuk-ag LLM'e gitmedi, bozuk-llm ve saglam gitti


def test_long_text_uses_chunk_and_top_chunks_selection(real_mode, monkeypatch):
    fake = _use_llm(
        monkeypatch,
        ReaderOutput(facts=[ExtractedFact(claim="Önemli bulgu.", quote="ANAHTAR veri", confidence=0.85)]),
    )
    filler = "dolgu metni " * 150
    long_text = f"{filler} {filler} ANAHTAR veri burada yer alıyor {filler} {filler}"
    monkeypatch.setattr(reader, "fetch_text", lambda url: long_text)

    out = reader.run(_state([_source("https://uzun.com/makale", sq_id="r1q1")]))

    assert len(out["facts"]) == 1
    assert len(fake.embed_calls) == 1
    # Sorgu hem Türkçe metni hem query_en'i içerir
    assert "RAG maliyeti nedir?" in fake.embed_calls[0][0]
    assert "RAG cost" in fake.embed_calls[0][0]
    assert "ANAHTAR veri" in fake.prompts[0]


def test_empty_claims_filtered_and_max_facts_per_source_capped(real_mode, monkeypatch):
    many = [ExtractedFact(claim="   ", quote="doğru alıntı 0", confidence=0.5)] + [
        ExtractedFact(claim=f"Bulgu {i}", quote=f"doğru alıntı {i}", confidence=0.7) for i in range(10)
    ]
    _use_llm(monkeypatch, ReaderOutput(facts=many))
    source_text = " ".join(f"doğru alıntı {i}." for i in range(10))
    monkeypatch.setattr(reader, "fetch_text", lambda url: source_text)

    out = reader.run(_state([_source("https://cok.com/1")]))
    assert len(out["facts"]) == reader.MAX_FACTS_PER_SOURCE
    assert [f.claim for f in out["facts"]] == [f"Bulgu {i}" for i in range(reader.MAX_FACTS_PER_SOURCE)]


def test_parallel_fetch_preserves_source_order(real_mode, monkeypatch):
    active = 0
    peak = 0
    lock = threading.Lock()

    def slow_fetch(url: str) -> str:
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.05)
        with lock:
            active -= 1
        return f"Metin {url}"

    _use_llm(
        monkeypatch,
        {
            "u1": ReaderOutput(facts=[ExtractedFact(claim="Birinci", quote="Metin https://u1.com")]),
            "u2": ReaderOutput(facts=[ExtractedFact(claim="İkinci", quote="Metin https://u2.com")]),
            "u3": ReaderOutput(facts=[ExtractedFact(claim="Üçüncü", quote="Metin https://u3.com")]),
        },
    )
    monkeypatch.setattr(reader, "fetch_text", slow_fetch)

    sources = [_source("https://u1.com"), _source("https://u2.com"), _source("https://u3.com")]
    out = reader.run(_state(sources))

    assert peak >= 2  # ThreadPoolExecutor gerçekten paralel çalıştı
    assert [f.claim for f in out["facts"]] == ["Birinci", "İkinci", "Üçüncü"]
    assert out["read_urls"] == ["https://u1.com", "https://u2.com", "https://u3.com"]


@pytest.mark.parametrize(
    "quote,source_text",
    [
        ("RAG improves accuracy by 42%", "Our RAG improves accuracy by 42% on small models."),
        ("RAG\nimproves   accuracy", "Our RAG improves accuracy on small models."),
        ("“RAG improves accuracy”", "Our RAG improves accuracy on small models."),
        ("İSTANBUL verisi doğru", "Deneyde istanbul verisi doğru çıktı."),
        ("7B-9B modelleri", "Bu çalışma 7B–9B modelleri üzerinde yapıldı."),
    ],
)
def test_quote_in_text_accepts_verified_quotes(quote, source_text):
    assert reader.quote_in_text(quote, source_text) is True


@pytest.mark.parametrize(
    "quote,source_text",
    [
        ("", "Herhangi bir kaynak metin."),
        ("   ", "Herhangi bir kaynak metin."),
        ("RAG", "RAG improves accuracy by 42%."),  # MIN_QUOTE_CHARS altında (çok kısa)
        ("accuracy by 99%", "RAG improves accuracy by 42%."),  # uydurma rakam
        ("tamamen uydurma bir cümle", "Kaynak metinde böyle bir ifade yok."),
    ],
)
def test_quote_in_text_rejects_missing_or_trivial_quotes(quote, source_text):
    assert reader.quote_in_text(quote, source_text) is False


def test_reader_drops_facts_whose_quote_is_not_in_source_text(real_mode, monkeypatch):
    _use_llm(
        monkeypatch,
        ReaderOutput(
            facts=[
                ExtractedFact(claim="Uydurma bulgu.", quote="models reach 99% accuracy", confidence=0.9),
                ExtractedFact(claim="Alıntısız bulgu.", quote="", confidence=0.8),
                ExtractedFact(claim="Gerçek bulgu.", quote="reduces hallucinations by 42%", confidence=0.85),
            ]
        ),
    )
    monkeypatch.setattr(
        reader,
        "fetch_text",
        lambda url: "Experiments show top-3 retrieval reduces hallucinations by 42% on 8B models.",
    )

    out = reader.run(_state([_source("https://kaynak.com/1")]))
    assert [f.claim for f in out["facts"]] == ["Gerçek bulgu."]
    assert out["read_urls"] == ["https://kaynak.com/1"]


def test_unverified_facts_do_not_consume_max_facts_cap(real_mode, monkeypatch):
    fake_facts = [
        ExtractedFact(claim="Uydurma 1", quote="kaynakta olmayan ifade 1", confidence=0.9),
        ExtractedFact(claim="Uydurma 2", quote="kaynakta olmayan ifade 2", confidence=0.9),
    ] + [
        ExtractedFact(claim=f"Gerçek {i}", quote=f"doğrulanmış ifade {i}", confidence=0.8)
        for i in range(reader.MAX_FACTS_PER_SOURCE + 2)
    ]
    _use_llm(monkeypatch, ReaderOutput(facts=fake_facts))
    source_text = " ".join(f"doğrulanmış ifade {i}." for i in range(reader.MAX_FACTS_PER_SOURCE + 2))
    monkeypatch.setattr(reader, "fetch_text", lambda url: source_text)

    out = reader.run(_state([_source("https://kaynak.com/2")]))
    assert len(out["facts"]) == reader.MAX_FACTS_PER_SOURCE
    assert [f.claim for f in out["facts"]] == [f"Gerçek {i}" for i in range(reader.MAX_FACTS_PER_SOURCE)]


def test_parallel_extraction_uses_llm_max_parallel_and_preserves_order(monkeypatch):
    monkeypatch.setattr(
        reader,
        "settings",
        dataclasses.replace(settings, llm_mode="real", llm_max_parallel=2),
    )

    active = 0
    peak = 0
    lock = threading.Lock()

    class SlowLLM(FakeLLM):
        def structured(self, prompt: str, schema: type, system: str = ""):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            time.sleep(0.05)
            with lock:
                active -= 1
            return super().structured(prompt, schema, system)

    slow = SlowLLM(
        {
            "u1": ReaderOutput(facts=[ExtractedFact(claim="Birinci", quote="Metin https://u1.com")]),
            "u2": ReaderOutput(facts=[ExtractedFact(claim="İkinci", quote="Metin https://u2.com")]),
            "u3": ReaderOutput(facts=[ExtractedFact(claim="Üçüncü", quote="Metin https://u3.com")]),
        }
    )
    monkeypatch.setattr(reader, "get_llm", lambda: slow)
    monkeypatch.setattr(embeddings, "get_llm", lambda: slow)
    monkeypatch.setattr(reader, "fetch_text", lambda url: f"Metin {url}")

    sources = [_source("https://u1.com"), _source("https://u2.com"), _source("https://u3.com")]
    out = reader.run(_state(sources))

    assert peak == 2  # LLM_MAX_PARALLEL=2 ile eşzamanlı çalıştı ve sınırı aşmadı
    assert [f.claim for f in out["facts"]] == ["Birinci", "İkinci", "Üçüncü"]


def test_reader_respects_reader_top_chunks_setting(monkeypatch):
    monkeypatch.setattr(
        reader,
        "settings",
        dataclasses.replace(settings, llm_mode="real", reader_top_chunks=2),
    )
    fake = _use_llm(
        monkeypatch,
        ReaderOutput(facts=[ExtractedFact(claim="Bulgu.", quote="ANAHTAR veri", confidence=0.9)]),
    )
    filler = "dolgu metni " * 150
    long_text = f"{filler} {filler} ANAHTAR veri burada {filler} {filler} {filler}"
    monkeypatch.setattr(reader, "fetch_text", lambda url: long_text)

    reader.run(_state([_source("https://uzun.com/1")]))
    # 2 parça seçildiğinde arada yalnızca 1 kez "---" ayırıcı olur
    assert fake.prompts[0].count("\n\n---\n\n") == 1


def test_reader_respects_reader_chunk_size_and_overlap_settings(monkeypatch):
    monkeypatch.setattr(
        reader,
        "settings",
        dataclasses.replace(
            settings,
            llm_mode="real",
            reader_top_chunks=2,
            reader_chunk_size=100,
            reader_chunk_overlap=20,
        ),
    )
    fake = _use_llm(
        monkeypatch,
        ReaderOutput(facts=[ExtractedFact(claim="Bulgu.", quote="ANAHTAR veri", confidence=0.9)]),
    )
    text = ("a" * 120) + " ANAHTAR veri " + ("b" * 200)
    monkeypatch.setattr(reader, "fetch_text", lambda url: text)

    reader.run(_state([_source("https://kucuk-parca.com/1")]))
    # embed çağrısı: [query, *chunks]; size=100, overlap=20 -> step=80 -> len(text)=334 -> 5 parça
    assert len(fake.embed_calls) == 1
    chunks_sent = fake.embed_calls[0][1:]
    assert len(chunks_sent) == 5
    assert all(len(c) <= 100 for c in chunks_sent)


def test_reader_clamps_overlap_below_chunk_size(monkeypatch):
    monkeypatch.setattr(
        reader,
        "settings",
        dataclasses.replace(
            settings,
            llm_mode="real",
            reader_top_chunks=1,
            reader_chunk_size=50,
            reader_chunk_overlap=100,
        ),
    )
    fake = _use_llm(monkeypatch, ReaderOutput())
    monkeypatch.setattr(reader, "fetch_text", lambda url: "x" * 60)

    reader.run(_state([_source("https://overlap.com/1")]))
    assert len(fake.embed_calls) == 1
    assert all(len(c) <= 50 for c in fake.embed_calls[0][1:])


def test_reader_prompt_includes_no_overgeneralization_rule_and_example(real_mode, monkeypatch):
    fake = _use_llm(monkeypatch, ReaderOutput())
    monkeypatch.setattr(reader, "fetch_text", lambda url: "Sample text about RAG citation verification.")

    reader.run(_state([_source("https://ornek.com/1")]))
    prompt = fake.prompts[0]
    assert "doğrudan söylediğinden fazlasını iddia etmemeli" in prompt
    assert "Yanlış `claim`" in prompt
    assert "Doğru `claim`" in prompt


def test_deduplicate_facts_merges_exact_and_near_duplicates_keeping_higher_confidence():
    f1 = Fact(
        claim="RAG küçük modellerde halüsinasyonu yüzde 42 azaltır.",
        source_url="https://a.com/1",
        quote="reduces hallucinations by 42%",
        sub_question_id="r1q1",
        confidence=0.7,
    )
    f2 = Fact(
        claim="rag küçük modellerde halüsinasyonu yüzde 42 azaltır!",
        source_url="https://b.com/2",
        quote="hallucinations drop by 42 percent",
        sub_question_id="r1q1",
        confidence=0.95,
    )
    f3 = Fact(
        claim="RAG küçük modellerde halüsinasyonu yüzde 42 oranında azaltır.",
        source_url="https://c.com/3",
        quote="42% fewer hallucinations",
        sub_question_id="r1q1",
        confidence=0.6,
    )

    out = reader.deduplicate_facts([f1, f2, f3])
    assert len(out) == 1
    assert out[0].source_url == "https://b.com/2"
    assert out[0].confidence == 0.95


def test_deduplicate_facts_preserves_similar_claims_with_different_numbers():
    f1 = Fact(
        claim="RAG 8B modellerde doğruluğu yüzde 42 artırır.",
        source_url="https://a.com/1",
        quote="improves accuracy by 42%",
        sub_question_id="r1q1",
        confidence=0.8,
    )
    f2 = Fact(
        claim="RAG 8B modellerde doğruluğu yüzde 65 artırır.",
        source_url="https://b.com/2",
        quote="improves accuracy by 65%",
        sub_question_id="r1q1",
        confidence=0.8,
    )

    out = reader.deduplicate_facts([f1, f2])
    assert len(out) == 2


def test_deduplicate_facts_drops_same_source_same_quote_rephrase():
    f1 = Fact(
        claim="RAG bellek kullanımını düşürür.",
        source_url="https://a.com/1",
        quote="External index lowers GPU memory footprint.",
        sub_question_id="r1q1",
        confidence=0.7,
    )
    f2 = Fact(
        claim="Harici indeks GPU bellek tüketimini azaltmaktadır.",
        source_url="https://a.com/1",
        quote="External index lowers GPU memory footprint.",
        sub_question_id="r1q1",
        confidence=0.9,
    )

    out = reader.deduplicate_facts([f1, f2])
    assert len(out) == 1
    assert out[0].confidence == 0.9


def test_reader_deduplicates_across_sources_and_previous_rounds(real_mode, monkeypatch):
    _use_llm(
        monkeypatch,
        {
            "k1": ReaderOutput(
                facts=[
                    ExtractedFact(
                        claim="İndeksleme maliyeti sorgu başına düşüktür.",
                        quote="indexing cost per query is low",
                        confidence=0.7,
                    ),
                    ExtractedFact(
                        claim="Önceki turda zaten bulunan bulgu.",
                        quote="already known fact from round 1",
                        confidence=0.95,
                    ),
                ]
            ),
            "k2": ReaderOutput(
                facts=[
                    ExtractedFact(
                        claim="indeksleme maliyeti sorgu başına düşüktür",
                        quote="low indexing cost per query",
                        confidence=0.9,
                    ),
                    ExtractedFact(
                        claim="Vektör araması milisaniyeler içinde tamamlanır.",
                        quote="vector search finishes in milliseconds",
                        confidence=0.85,
                    ),
                ]
            ),
        },
    )
    monkeypatch.setattr(
        reader,
        "fetch_text",
        lambda url: (
            "indexing cost per query is low. already known fact from round 1. "
            "low indexing cost per query. vector search finishes in milliseconds."
        ),
    )

    st = _state([_source("https://k1.com/1"), _source("https://k2.com/2")])
    st["facts"] = [
        Fact(
            claim="Önceki turda zaten bulunan bulgu.",
            source_url="https://eski.com/0",
            quote="already known fact from round 1",
            sub_question_id="r1q1",
            confidence=0.8,
        )
    ]

    out = reader.run(st)
    assert len(out["facts"]) == 2
    assert [f.claim for f in out["facts"]] == [
        "indeksleme maliyeti sorgu başına düşüktür",
        "Vektör araması milisaniyeler içinde tamamlanır.",
    ]
    assert out["facts"][0].source_url == "https://k2.com/2"
    assert out["facts"][0].confidence == 0.9


def test_deduplicate_facts_keeps_same_claim_for_different_sub_questions():
    a = Fact(
        claim="RAG modelleri halüsinasyon oranını azaltır.",
        source_url="https://a.com/1",
        quote="RAG reduces hallucination rates.",
        sub_question_id="r1q1",
        confidence=0.8,
    )
    b = Fact(
        claim="RAG modelleri halüsinasyon oranını azaltır.",
        source_url="https://b.com/2",
        quote="RAG reduces hallucination rates.",
        sub_question_id="r1q2",
        confidence=0.8,
    )

    same_round = reader.deduplicate_facts([a, b])
    assert [f.sub_question_id for f in same_round] == ["r1q1", "r1q2"]

    next_round = reader.deduplicate_facts([b], existing=[a])
    assert [f.sub_question_id for f in next_round] == ["r1q2"]
