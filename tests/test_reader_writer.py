"""Reader–Writer sözleşmesi: ağsız test, model kalitesi için ayrı gerçek deneme gerekir."""

import dataclasses

from agents import reader, writer
from config import settings
from graph.state import Plan, Source, SubQuestion


def test_english_source_to_turkish_report(monkeypatch):
    real = dataclasses.replace(settings, llm_mode="real", llm_max_parallel=1)
    monkeypatch.setattr(reader, "settings", real)
    monkeypatch.setattr(writer, "settings", real)
    quote = "In this sample, error rates fell from 12% to 8%."
    claim = "Bu örneklemde hata oranı %12'den %8'e düştü."
    url = "https://example.com/study"
    source = Source(url=url, title="Sample study", sub_question_id="r1q1")
    state = {
        "question": "Hata oranı nasıl değişti?",
        "plan": Plan(sub_questions=[SubQuestion(id="r1q1", text="Hata oranı", query_en="error rate")]),
        "sources": [source],
    }
    monkeypatch.setattr(reader, "fetch_text", lambda _: quote)

    class ReaderFake:
        def structured(self, prompt, schema, system=""):
            assert quote in prompt
            return schema(facts=[
                {"claim": claim, "quote": quote, "confidence": 0.9},
                {"claim": "Desteksiz iddia", "quote": "Not in the source", "confidence": 0.9},
            ])

    class WriterFake:
        def structured(self, prompt, schema, system=""):
            assert f"[1] {claim}" in prompt
            assert "Desteksiz iddia" not in prompt
            return schema(body=f"# Gereksiz başlık\n\n## Özet\n{claim} [1].")

    monkeypatch.setattr(reader, "get_llm", lambda: ReaderFake())
    monkeypatch.setattr(writer, "get_llm", lambda: WriterFake())
    extracted = reader.run(state)
    assert len(extracted["facts"]) == 1
    fact = extracted["facts"][0]
    assert (fact.claim, fact.quote, fact.source_url, fact.sub_question_id) == (claim, quote, url, "r1q1")
    report = writer.run({**state, **extracted})["report"]
    assert claim in report.markdown
    assert "Gereksiz başlık" not in report.markdown
    assert [(c.number, c.url) for c in report.citations] == [(1, url)]
