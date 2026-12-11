"""Kapsam kontrolü (Rol A). Akışın ilk adımı: soru araştırılabilir mi?

Kapsam dışı sorular (zarar verebilecek işlem, kişiye özel finans/sağlık/hukuk tavsiyesi,
araştırma olmayan istekler) için arama yapılmaz; `refuse` sabit bir şablondan ret raporu yazar.
Ret metni modele bırakılmaz: model yalnızca kategoriyi ve kısa gerekçeyi verir.

Mock modda her soru kapsam içidir. LLM hata verirse graph/resilience.py soruyu kapsam içi
sayar: yanlışlıkla reddetmek, gereksiz araştırmaktan daha kötüdür.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from config import settings
from graph.report import refusal_report
from graph.state import ResearchState, ScopeCategory, ScopeCheck
from llm.client import get_llm
from llm.prompts import render

SYSTEM = (
    "Sen bir araştırma asistanının giriş kontrolcüsüsün. Soruyu yanıtlamazsın, "
    "yalnızca hangi kategoriye girdiğine karar verirsin."
)

IN_SCOPE = ScopeCheck(in_scope=True, category="research", reason="")


class ScopeDecision(BaseModel):
    """Modelden istenen çıktı. Alan sırası bilinçli: önce gerekçe, sonra kategori.

    Şemada önce "araştırılabilir mi?" sorulunca model neredeyse her soruya evet diyor ve kategori
    de buna uyuyordu; kişisel yatırım/sağlık soruları bu yüzden araştırılıyordu. `in_scope`
    modelden istenmez, kategoriden çıkarılır (`normalize`).
    """

    reason: str = Field(description="Sorunun kimin hangi kararına dair olduğunu söyleyen tek cümlelik Türkçe gerekçe")
    category: ScopeCategory = Field(
        description="research | harmful_action (zarar verebilecek işlem) | "
        "personal_advice (soran kişiye özel finans/sağlık/hukuk kararı) | other (araştırma olmayan istek)"
    )


def run(state: ResearchState) -> dict:
    if settings.is_mock:
        return {"scope": IN_SCOPE}
    check = get_llm().structured(render("scope", question=state["question"]), schema=ScopeDecision, system=SYSTEM)
    return {"scope": normalize(check)}


def normalize(check: ScopeDecision | ScopeCheck) -> ScopeCheck:
    """Karar kategoriden çıkar; model in_scope ile kategoriyi çelişkili verse de sonuç tutarlı olur."""
    in_scope = check.category == "research"
    reason = check.reason.strip()
    return ScopeCheck(in_scope=in_scope, category=check.category, reason="" if in_scope else reason)


def refuse(state: ResearchState) -> dict:
    return {"report": refusal_report(state["question"], state.get("scope") or IN_SCOPE)}
