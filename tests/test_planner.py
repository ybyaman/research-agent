import dataclasses
import os

import pytest

from agents import planner
from config import settings
from graph.state import Critique
from llm.client import LLMError


class FakeLLM:
    def __init__(self, answer):
        self.answer = answer
        self.prompts = []

    def structured(self, prompt, schema):
        self.prompts.append(prompt)
        if isinstance(self.answer, Exception):
            raise self.answer
        return schema.model_validate({"sub_questions": self.answer})


@pytest.fixture
def real_mode(monkeypatch):
    monkeypatch.setattr(planner, "settings", dataclasses.replace(settings, llm_mode="real", max_subquestions=2))


def _use(monkeypatch, answer):
    fake = FakeLLM(answer)
    monkeypatch.setattr(planner, "get_llm", lambda: fake)
    return fake


def _item(text, query):
    return {"text": text, "query_en": query}


def test_first_round_ids_queries_and_limit(real_mode, monkeypatch):
    fake = _use(monkeypatch, [_item("Tanım nedir?", "definition"), _item("Maliyet nedir?", "cost"),
                             _item("Risk nedir?", "risk")])
    out = planner.run({"question": "RAG nedir?", "round": 0})
    subs = out["plan"].sub_questions
    assert set(out) == {"round", "plan"}
    assert out["round"] == 1
    assert [s.id for s in subs] == ["r1q1", "r1q2"]
    assert [s.search_query for s in subs] == ["definition", "cost"]
    assert "RAG nedir?" in fake.prompts[0]
    assert "En fazla 2" in fake.prompts[0]


def test_second_round_uses_gaps_and_new_ids(real_mode, monkeypatch):
    fake = _use(monkeypatch, [_item("RAG maliyeti nedir?", "RAG cost")])
    out = planner.run({"question": "RAG nedir?", "round": 1,
                       "critique": Critique(verdict="needs_more", gaps=["RAG maliyeti"])})
    assert out["round"] == 2
    assert [s.id for s in out["plan"].sub_questions] == ["r2q1"]
    assert "- RAG maliyeti" in fake.prompts[0]
    assert "Yalnızca aşağıdaki eksikleri planla" in fake.prompts[0]


def test_blank_and_duplicate_items_filtered(real_mode, monkeypatch):
    _use(monkeypatch, [_item(" ", "empty"), _item("Boş sorgu", " "), _item(" Maliyet ", " cost "),
                       _item("maliyet", "other"), _item("Risk", "risk")])
    subs = planner.run({"question": "RAG"})["plan"].sub_questions
    assert [(s.id, s.text, s.query_en) for s in subs] == [
        ("r1q1", "Maliyet", "cost"), ("r1q2", "Risk", "risk")]


def test_no_gaps_in_later_round_skips_model(real_mode, monkeypatch):
    fake = _use(monkeypatch, [])
    out = planner.run({"question": "RAG", "round": 1, "critique": Critique(verdict="needs_more")})
    assert out["round"] == 2 and not out["plan"].sub_questions
    assert fake.prompts == []


def test_first_round_ignores_stale_critique(real_mode, monkeypatch):
    fake = _use(monkeypatch, [_item("Tanım", "definition")])
    planner.run({"question": "RAG", "round": 0,
                 "critique": Critique(verdict="needs_more", gaps=["eski eksik"])})
    assert "eski eksik" not in fake.prompts[0]


def test_model_error_propagates(real_mode, monkeypatch):
    _use(monkeypatch, LLMError("model hatası"))
    with pytest.raises(LLMError, match="model hatası"):
        planner.run({"question": "RAG"})


def test_empty_model_output_raises(real_mode, monkeypatch):
    _use(monkeypatch, [])
    with pytest.raises(LLMError):
        planner.run({"question": "RAG"})


def test_mock_never_calls_model(monkeypatch):
    monkeypatch.setattr(planner, "settings", dataclasses.replace(settings, llm_mode="mock", max_subquestions=3))
    fake = _use(monkeypatch, AssertionError("mock LLM çağırmamalı"))
    first = planner.run({"question": "RAG"})
    second = planner.run({"question": "RAG", "round": first["round"],
                          "critique": Critique(verdict="needs_more", gaps=["Maliyet"])})
    assert [s.id for s in first["plan"].sub_questions] == ["r1q1", "r1q2", "r1q3"]
    assert [(s.id, s.text) for s in second["plan"].sub_questions] == [("r2q1", "Maliyet")]
    assert fake.prompts == []


@pytest.mark.skipif(not os.getenv("RUN_OLLAMA_TESTS"), reason="RUN_OLLAMA_TESTS=1 ile çalışır")
def test_real_ollama_planner(real_mode):
    subs = planner.run({"question": "Güneş enerjisinin avantajları nelerdir?"})["plan"].sub_questions
    assert 1 <= len(subs) <= 2
    assert all(s.text.strip() and s.query_en.strip() for s in subs)
