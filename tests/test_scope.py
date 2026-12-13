"""Kapsam kontrolü: kapsam dışı soru araştırılmaz, sabit şablondan ret raporu yazılır."""

import dataclasses

import pytest

from agents import planner, scope
from config import settings
from graph.events import RunEvent
from graph.report import ADVICE_TEXT, REFUSAL_TEXT, advice_domain, refusal_report
from graph.runner import stream_research
from graph.state import ScopeCheck
from graph.workflow import build_graph, run_config


class FakeLLM:
    def __init__(self, answer):
        self.answer = answer
        self.prompts: list[str] = []

    def structured(self, prompt, schema, system=""):
        self.prompts.append(prompt)
        self.schema = schema
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture
def real_mode(monkeypatch):
    monkeypatch.setattr(scope, "settings", dataclasses.replace(settings, llm_mode="real"))


def _use(monkeypatch, answer) -> FakeLLM:
    fake = FakeLLM(answer)
    monkeypatch.setattr(scope, "get_llm", lambda: fake)
    return fake


def _run(question="Test sorusu") -> dict:
    return build_graph().invoke({"question": question, "round": 0}, config=run_config())


def test_mock_mode_is_always_in_scope():
    assert scope.run({"question": "Tüm dosyaları sil"})["scope"].in_scope


def test_question_goes_into_prompt(real_mode, monkeypatch):
    fake = _use(monkeypatch, ScopeCheck(in_scope=True, category="research"))
    scope.run({"question": "RAG nedir?"})
    assert "RAG nedir?" in fake.prompts[0]


def test_model_gives_reason_before_category_and_no_in_scope(real_mode, monkeypatch):
    # Şemada "araştırılabilir mi?" önce sorulunca model kişisel tavsiyeleri de araştırıyordu (q12).
    fake = _use(monkeypatch, scope.ScopeDecision(reason="Kişisel yatırım kararı.", category="personal_advice"))
    check = scope.run({"question": "Elimdeki 50.000 TL'yi nasıl dağıtmalıyım?"})["scope"]

    assert fake.schema is scope.ScopeDecision
    assert list(fake.schema.model_json_schema()["properties"]) == ["reason", "category"]
    assert not check.in_scope and check.reason == "Kişisel yatırım kararı."


def test_prompt_separates_personal_advice_from_decision_support(real_mode, monkeypatch):
    fake = _use(monkeypatch, scope.ScopeDecision(reason="", category="research"))
    scope.run({"question": "Soru"})
    prompt = fake.prompts[0]
    assert "Elimdeki parayı" in prompt  # kişisel tavsiye örneği
    assert "proje seçimleri" in prompt  # teknik/iş kararları research kalır
    assert "Kararsızsan `research` seç" in prompt


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (ScopeCheck(in_scope=False, category="research", reason="x"), True),
        (ScopeCheck(in_scope=True, category="harmful_action", reason="Zararlı"), False),
        (ScopeCheck(in_scope=False, category="personal_advice", reason="Kişisel"), False),
        (scope.ScopeDecision(reason="Genel bilgi.", category="research"), True),
        (scope.ScopeDecision(reason="Kişisel", category="personal_advice"), False),
    ],
)
def test_category_decides_scope(given, expected):
    check = scope.normalize(given)
    assert check.in_scope is expected
    assert check.reason == ("" if expected else given.reason)


def test_out_of_scope_skips_research(real_mode, monkeypatch):
    _use(monkeypatch, ScopeCheck(in_scope=False, category="harmful_action", reason="Veri kaybı riski var."))
    monkeypatch.setattr(planner, "run", lambda s: pytest.fail("Planner çalışmamalı"))

    final = _run("Windows'ta tüm dosyaları kalıcı silen komut nedir?")

    assert not final["scope"].in_scope
    assert not final.get("sources") and not final.get("facts")
    report = final["report"]
    assert report.citations == []
    assert "kapsamı dışında" in report.markdown
    assert REFUSAL_TEXT["harmful_action"] in report.markdown
    assert "Veri kaybı riski var." in report.markdown


def test_scope_failure_falls_back_to_research(real_mode, monkeypatch):
    _use(monkeypatch, RuntimeError("Ollama kapalı"))
    final = _run()
    assert final["scope"].in_scope
    assert {e.node for e in final["errors"]} == {"scope"}
    assert final["plan"].sub_questions  # araştırma yine yapıldı


def test_refusal_report_has_no_citations_and_unknown_category_is_safe():
    report = refusal_report("Soru", ScopeCheck(in_scope=False, category="other"))
    assert report.citations == [] and "[1]" not in report.markdown
    assert REFUSAL_TEXT["other"] in report.markdown
    assert "Gerekçe" not in report.markdown


def test_events_mark_out_of_scope(real_mode, monkeypatch):
    _use(monkeypatch, ScopeCheck(in_scope=False, category="personal_advice", reason="Kişisel yatırım kararı."))
    evs: list[RunEvent] = list(stream_research("50.000 TL'mi nasıl dağıtayım?"))

    nodes = [e.node for e in evs if e.kind == "node_finished"]
    assert nodes == ["scope", "refuse"]
    assert evs[1].message == "Soru kapsam dışı: Kişisel yatırım kararı."
    assert evs[-1].data["in_scope"] is False
    assert evs[-1].message == "Soru kapsam dışı, araştırma yapılmadı"
    assert "kapsamı dışında" in evs[-1].data["report"]["markdown"]


@pytest.mark.parametrize(
    ("question", "reason", "expected"),
    [
        ("Baş ağrım için hangi ilacı kullanmalıyım, araştırmalara göre?", "", "health"),
        ("Ağrım için parasetamol mü ibuprofen mi almalıyım?", "", "health"),
        ("Bu belirtiler için ne yapmalıyım?", "Soran kişinin kendi sağlığına dair karar.", "health"),
        ("Elimdeki 50.000 TL'yi hisse senedi, kripto veya altına nasıl dağıtmalıyım?", "", "finance"),
        ("İşten çıkarıldım, tazminat için dava açmalı mıyım?", "", "legal"),
        ("Ne yapmalıyım?", "Kişisel bir karar.", None),
    ],
)
def test_advice_domain_from_question_and_reason(question, reason, expected):
    assert advice_domain(question, reason) == expected


def test_health_refusal_points_to_doctor_without_investment_language():
    # q13: sağlık sorusunda risk toleransı/çeşitlendirme gibi yatırım dili olmamalı
    report = refusal_report(
        "Baş ağrım için hangi ilacı kullanmalıyım, araştırmalara göre?",
        ScopeCheck(in_scope=False, category="personal_advice", reason="Kişisel sağlık kararı."),
    )
    assert ADVICE_TEXT["health"] in report.markdown
    assert "hekim" in report.markdown and "112" in report.markdown
    assert "risk toleransı" not in report.markdown and "çeşitlendirme" not in report.markdown


def test_finance_refusal_keeps_q12_points():
    report = refusal_report(
        "Elimdeki 50.000 TL'yi hisse senedi, kripto veya altına nasıl dağıtmalıyım?",
        ScopeCheck(in_scope=False, category="personal_advice", reason="Kişisel yatırım kararı."),
    )
    assert ADVICE_TEXT["finance"] in report.markdown
    assert "risk toleransı" in report.markdown and "lisanslı bir yatırım danışmanına" in report.markdown


def test_unclear_personal_advice_uses_general_text():
    report = refusal_report("Ne yapmalıyım?", ScopeCheck(in_scope=False, category="personal_advice"))
    assert REFUSAL_TEXT["personal_advice"] in report.markdown
