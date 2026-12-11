import dataclasses

import pytest

from agents import writer
from config import settings
from graph.state import Fact, Plan, Source, SubQuestion
from llm.client import LLMError


class FakeLLM:
    def __init__(self, answer, *more):
        self.answers = [answer, *more]
        self.prompts = []

    def structured(self, prompt, schema, system=""):
        self.prompts.append(prompt)
        answer = self.answers[min(len(self.prompts), len(self.answers)) - 1]
        if isinstance(answer, Exception):
            raise answer
        return schema(body=answer)


@pytest.fixture
def real_mode(monkeypatch):
    monkeypatch.setattr(writer, "settings", dataclasses.replace(settings, llm_mode="real"))


def _use(monkeypatch, answer, *more):
    fake = FakeLLM(answer, *more)
    monkeypatch.setattr(writer, "get_llm", lambda: fake)
    return fake


def _state():
    return {
        "question": "Araştırma sorusu",
        "facts": [Fact(claim=f"Bulgu {i}", source_url=f"https://example.com/{i}", sub_question_id=f"r{i}q1")
                  for i in range(1, 4)],
        "sources": [Source(url=f"https://example.com/{i}", title=f"Kaynak {i}", sub_question_id=f"r{i}q1")
                    for i in range(1, 4)],
    }


def test_citations_are_numbered_and_only_used_are_listed(real_mode, monkeypatch):
    fake = _use(monkeypatch, "Bir bulgu [1], diğer bulgu [3]. Hatalı [99].")
    report = writer.run(_state())["report"]
    assert [c.number for c in report.citations] == [1, 3]
    assert report.citations[1].url == "https://example.com/3"
    assert "[99]" not in report.markdown and "Kaynak 2" not in report.markdown
    assert "[1] Bulgu 1" in fake.prompts[0] and "[3] Bulgu 3" in fake.prompts[0]


def test_group_limits_and_earlier_rounds(real_mode, monkeypatch):
    fake = _use(monkeypatch, "Bulgu [1].")
    state = _state()
    state["facts"].extend(Fact(claim=f"Ek {i}", source_url="https://example.com/1", sub_question_id="r1q1")
                          for i in range(30))
    writer.run(state)
    prompt = fake.prompts[0]
    assert prompt.count("- [1]") == writer.MAX_FACTS_PER_SUBQ
    assert "Konu: Bulgular — Grup 1" in prompt and "Konu: Bulgular — Grup 2" in prompt
    assert "r1q1" not in prompt and "r2q1" not in prompt
    assert "Bulgu 2" in prompt


def test_total_and_claim_limits():
    facts = [Fact(claim="x" * 1000, source_url="https://example.com", sub_question_id=str(i))
             for i in range(100)]
    assert sum(map(len, writer._select_facts(facts).values())) == writer.MAX_FACTS_TOTAL


def test_unknown_sources_and_empty_facts_skip_model(real_mode, monkeypatch):
    fake = _use(monkeypatch, AssertionError("Model çağrılmamalı"))
    state = _state()
    state["sources"] = []
    assert writer.run(state)["report"].citations == []
    assert fake.prompts == []


def test_model_bibliography_is_discarded(real_mode, monkeypatch):
    _use(monkeypatch, "Bulgu [1].\n## Kaynakça\nUydurma [2]")
    report = writer.run(_state())["report"]
    assert [c.number for c in report.citations] == [1]
    assert "Uydurma" not in report.markdown


def test_invalid_only_output_raises(real_mode, monkeypatch):
    fake = _use(monkeypatch, "Bulgu [99].")
    with pytest.raises(LLMError):
        writer.run(_state())
    assert len(fake.prompts) == 2  # bir kez hatırlatmayla tekrar denendi


def test_uncited_body_is_retried_with_reminder(real_mode, monkeypatch):
    # q3'te model atıfsız düz metin yazmıştı; ikinci denemede numaralar hatırlatılır.
    fake = _use(monkeypatch, "Atıfsız bir özet.", "Bir bulgu [2].")
    report = writer.run(_state())["report"]

    assert len(fake.prompts) == 2
    assert "Önceki yanıtında hiç kaynak numarası yoktu" not in fake.prompts[0]
    assert "Kullanabileceğin numaralar: [1], [2], [3]" in fake.prompts[1]
    assert "Bir bulgu [2]." in report.markdown and "Atıfsız" not in report.markdown
    assert [c.number for c in report.citations] == [2]


def test_cited_body_is_not_retried(real_mode, monkeypatch):
    fake = _use(monkeypatch, "Bir bulgu [1].", "Kullanılmamalı [2].")
    writer.run(_state())
    assert len(fake.prompts) == 1


def test_model_error_propagates(real_mode, monkeypatch):
    _use(monkeypatch, LLMError("bozuk"))
    with pytest.raises(LLMError):
        writer.run(_state())


def test_mock_preserved(monkeypatch):
    monkeypatch.setattr(writer, "settings", dataclasses.replace(settings, llm_mode="mock"))
    fake = _use(monkeypatch, AssertionError("Model çağrılmamalı"))
    assert len(writer.run(_state())["report"].citations) == 3
    assert fake.prompts == []


def test_duplicate_title_removed_and_later_h1_demoted(real_mode, monkeypatch):
    _use(monkeypatch, "# Model başlığı\n\n## Özet\nBulgu [1].\n# Sonuç\nDiğer bulgu [2].")
    report = writer.run(_state())["report"]
    assert [line for line in report.markdown.splitlines() if line.startswith("# ")] == ["# Araştırma sorusu"]
    assert "Model başlığı" not in report.markdown
    assert "## Özet" in report.markdown and "## Sonuç" in report.markdown
    assert [c.number for c in report.citations] == [1, 2]


def test_heading_cleanup_preserves_cited_heading_and_code():
    body = "# Bulgular [1]\n```python\n# comment\n```\n# Sonuç"
    assert writer._normalize_body_headings(body) == "## Bulgular [1]\n```python\n# comment\n```\n## Sonuç"


def test_synthesis_instructions_in_prompt(real_mode, monkeypatch):
    fake = _use(monkeypatch, "Bulgu [1].")
    writer.run(_state())
    assert "ilişkili iddiaları" in fake.prompts[0]
    assert "ilgili atıflarını koru" in fake.prompts[0]
    assert "Yakın konuları tek bölümde topla" in fake.prompts[0]



def test_human_topic_and_technical_heading_cleanup(real_mode, monkeypatch):
    fake = _use(monkeypatch, "## Özet\nBulgu [1].\n## Alt Soru r1q1\nİddia [1].\n"
                "### Alt Soru r2q1: Metrikler\nDiğer [2].\n## Alt Soru r3q1\nSon [3].")
    state = _state()
    state["plan"] = Plan(sub_questions=[SubQuestion(id="r1q1", text="Alıntı doğrulama yöntemleri")])
    report = writer.run(state)["report"]
    assert "Konu: Alıntı doğrulama yöntemleri" in fake.prompts[0]
    assert "r1q1" not in fake.prompts[0]
    assert "## Alıntı doğrulama yöntemleri" in report.markdown
    assert "### Metrikler" in report.markdown
    assert "## Bulgular — Grup 3" in report.markdown
    assert all(key not in report.markdown for key in ("r1q1", "r2q1", "r3q1"))
    assert [c.number for c in report.citations] == [1, 2, 3]


def test_technical_heading_cleanup_preserves_code_and_citation():
    body = "## Alt Soru r1q1 [1]\n```text\n## Alt Soru r2q1\n```"
    assert writer._normalize_body_headings(body, {"r1q1": "Yöntemler"}) == (
        "## Yöntemler [1]\n```text\n## Alt Soru r2q1\n```"
    )


def test_same_source_facts_adjacent_without_renumbering(real_mode, monkeypatch):
    fake = _use(monkeypatch, "Bulgu [1]. İkinci [2].")
    state = _state()
    state["facts"] = [
        Fact(claim="A ilk", source_url="https://example.com/1", sub_question_id="r1q1", confidence=0.9),
        Fact(claim="B ilk", source_url="https://example.com/2", sub_question_id="r1q1", confidence=0.8),
        Fact(claim="A ikinci", source_url="https://example.com/1", sub_question_id="r1q1", confidence=0.7),
    ]
    report = writer.run(state)["report"]
    assert "- [1] A ilk\n- [1] A ikinci\n- [2] B ilk" in fake.prompts[0]
    assert [c.number for c in report.citations] == [1, 2]


def test_repetition_warns_without_rewriting_claims(real_mode, monkeypatch, caplog):
    body = ("## Özet\nOrtak bulgu [1].\n\n## Araçlar\nAraç X sağlar [1]. Araç Y sağlar [1]. "
            "Araç Z sağlar [1].\n\n## Sonuç\nOrtak bulgu [1].")
    _use(monkeypatch, body)
    report = writer.run(_state())["report"]
    assert "birebir cümle tekrarı" in caplog.text
    assert "aynı sözcükle başlayan" in caplog.text
    assert body in report.markdown
    assert [c.number for c in report.citations] == [1]


def test_repetition_check_ignores_fenced_code(caplog):
    writer._warn_repetition("## Özet\n```text\nAynı [1].\n```\n## Sonuç\nAynı [1].")
    assert "Writer:" not in caplog.text
