"""Planner (Rol C). Soruyu alt sorulara böler; sonraki turlarda eksiklere odaklanır."""

from pydantic import BaseModel, Field

from config import settings
from graph.state import Plan, ResearchState, SubQuestion
from llm.client import LLMError, get_llm
from llm.prompts import render


class PlannedQuestion(BaseModel):
    text: str = Field(description="Türkçe, tek başına aranabilir alt soru")
    query_en: str = Field(description="İngilizce, kısa akademik arama sorgusu")


class PlannerOutput(BaseModel):
    sub_questions: list[PlannedQuestion]


def run(state: ResearchState) -> dict:
    rnd = state.get("round", 0) + 1
    limit = max(0, settings.max_subquestions)
    critique = state.get("critique")
    gaps = [g.strip() for g in critique.gaps if g.strip()] if rnd > 1 and critique else []

    if limit == 0 or (rnd > 1 and not gaps):
        return {"round": rnd, "plan": Plan(sub_questions=[])}

    if settings.is_mock:
        topics = _mock_topics(state["question"], gaps)
    else:
        gap_context = (
            "Yalnızca aşağıdaki eksikleri planla; cevaplanmış konuları yeniden planlama:\n"
            + "\n".join(f"- {gap}" for gap in gaps)
            if gaps else "İlk tur: kullanıcı sorusunun temel boyutlarını planla."
        )
        result = get_llm().structured(
            render("planner", question=state["question"], max_subquestions=str(limit), gaps=gap_context),
            schema=PlannerOutput,
        )
        topics = [(item.text, item.query_en) for item in result.sub_questions]

    subs: list[SubQuestion] = []
    seen: set[str] = set()
    for text, query_en in topics:
        text, query_en = text.strip(), query_en.strip()
        key = " ".join(text.split()).casefold()
        if not text or key in seen or (not settings.is_mock and not query_en):
            continue
        seen.add(key)
        subs.append(SubQuestion(id=f"r{rnd}q{len(subs) + 1}", text=text, query_en=query_en))
        if len(subs) >= limit:
            break

    if not subs and not settings.is_mock:
        raise LLMError("Planner geçerli alt soru üretemedi.")
    return {"round": rnd, "plan": Plan(sub_questions=subs)}


def _mock_topics(question: str, gaps: list[str]) -> list[tuple[str, str]]:
    """Mevcut ağsız test davranışını korur; gerçek çeviri yapmaz."""
    if gaps:
        return [(gap, "") for gap in gaps]
    return [
        (f"{question} — tanım ve arka plan", f"{question} definition background"),
        (f"{question} — güncel yaklaşımlar", f"{question} recent approaches"),
        (f"{question} — sınırlamalar", f"{question} limitations"),
    ]
