"""Planner (Rol C). Soruyu alt sorulara böler; 2. turda Critic'in eksiklerine odaklanır.

TODO(C): mock yerine llm.structured(..., schema=Plan) ile gerçek plan üret.
Her alt soru için `text` Türkçe, `query_en` İngilizce arama sorgusu olmalı.
"""

from config import settings
from graph.state import Plan, ResearchState, SubQuestion


def run(state: ResearchState) -> dict:
    rnd = state.get("round", 0) + 1
    critique = state.get("critique")

    if critique and critique.gaps:
        topics = [(g, "") for g in critique.gaps]
    else:
        q = state["question"]
        topics = [
            (f"{q} — tanım ve arka plan", f"{q} definition background"),
            (f"{q} — güncel yaklaşımlar", f"{q} recent approaches"),
            (f"{q} — sınırlamalar", f"{q} limitations"),
        ]

    subs = [SubQuestion(id=f"r{rnd}q{i + 1}", text=t, query_en=en) for i, (t, en) in enumerate(topics)]
    return {"round": rnd, "plan": Plan(sub_questions=subs[: settings.max_subquestions])}
