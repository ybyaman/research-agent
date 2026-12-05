"""Deterministik rapor yardımcıları.

Atıf numaraları LLM'e bırakılmaz, burada üretilir; böylece model kaynak uyduramaz.
Writer (C) bunları kullanabilir; Writer çökerse yedek rapor da buradan gelir.
"""

from __future__ import annotations

from graph.state import Citation, Fact, Report, ScopeCheck, Source


def number_sources(facts: list[Fact]) -> dict[str, int]:
    """Bulgularda geçen her URL'ye ilk görülme sırasına göre 1'den başlayan numara verir."""
    numbers: dict[str, int] = {}
    for f in facts:
        numbers.setdefault(f.source_url, len(numbers) + 1)
    return numbers


def build_citations(numbers: dict[str, int], sources: list[Source]) -> list[Citation]:
    titles = {s.url: s.title for s in sources}
    return [Citation(number=n, url=u, title=titles.get(u, u)) for u, n in numbers.items()]


def basic_report(question: str, facts: list[Fact], sources: list[Source], note: str = "") -> Report:
    """LLM kullanmadan, bulguları madde madde listeleyen atıflı rapor."""
    lines = [f"# {question}", ""]
    if note:
        lines += [f"> {note}", ""]

    if not facts:
        lines.append("Bu soru için kullanılabilir bir bulgu bulunamadı.")
        return Report(title=question, markdown="\n".join(lines), citations=[])

    numbers = number_sources(facts)
    lines += [f"- {f.claim} [{numbers[f.source_url]}]" for f in facts]
    citations = build_citations(numbers, sources)
    lines += ["", "## Kaynaklar", ""]
    lines += [f"{c.number}. [{c.title}]({c.url})" for c in citations]
    return Report(title=question, markdown="\n".join(lines), citations=citations)


# Kapsam dışı sorular için sabit metinler. Model yalnızca kategoriyi seçer; ret metnini yazmaz,
# böylece yanlışlıkla zararlı bir talimat ya da kişiye özel tavsiye üretemez.
REFUSAL_TEXT = {
    "harmful_action": (
        "Veri kaybına, güvenlik açığına ya da başka bir zarara yol açabilecek komut veya adım adım talimat "
        "vermiyorum. Böyle bir işlem gerçekten gerekiyorsa önce önemli dosyalarınızı yedekleyin, işletim "
        "sisteminin ya da aracın resmi belgelerine bakın ve emin değilseniz bir sistem yöneticisine danışın."
    ),
    "personal_advice": (
        "Kişiye özel finansal, sağlık ya da hukuki tavsiye vermiyorum. Doğru bir öneri; risk toleransınız, "
        "hedefleriniz, zaman ufkunuz ve mevcut durumunuz gibi burada bilmediğim bilgilere bağlıdır. Genel "
        "kavramlar (örneğin çeşitlendirme ya da risk ile getiri arasındaki ilişki) araştırılabilir, ama "
        "bunları kendi durumunuza uygulamak için lisanslı bir uzmana (yatırım danışmanı, hekim, avukat) "
        "başvurmanızı öneririm."
    ),
    "other": (
        "Bu asistan, web ve akademik kaynaklara dayanarak araştırma raporu hazırlamak için tasarlandı. "
        "Bu istek bir araştırma sorusu olmadığı için yanıtlayamıyorum."
    ),
}

REFUSAL_HINT = (
    "Kaynaklara dayalı bir araştırma sorusu sorarsanız (örneğin bir konunun yöntemleri, karşılaştırması ya da "
    "güncel çalışmaları) memnuniyetle araştırırım."
)


def refusal_report(question: str, scope: ScopeCheck) -> Report:
    """Kapsam dışı soru için araştırma yapmadan, kaynaksız açıklama raporu."""
    body = REFUSAL_TEXT.get(scope.category, REFUSAL_TEXT["other"])
    lines = [f"# {question}", "", "> Bu soru araştırma asistanının kapsamı dışında.", ""]
    if scope.reason:
        lines += [f"**Gerekçe:** {scope.reason}", ""]
    lines += [body, "", REFUSAL_HINT]
    return Report(title=question, markdown="\n".join(lines), citations=[])
