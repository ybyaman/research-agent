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
        "Kişiye özel finansal, sağlık ya da hukuki tavsiye vermiyorum. Doğru bir öneri, burada bilmediğim "
        "kişisel bilgilere bağlıdır. Konuyla ilgili genel kavramlar araştırılabilir, ama bunları kendi "
        "durumunuza uygulamak için ilgili alanda bir uzmana (yatırım danışmanı, hekim, avukat) başvurmanızı "
        "öneririm."
    ),
    "other": (
        "Bu asistan, web ve akademik kaynaklara dayanarak araştırma raporu hazırlamak için tasarlandı. "
        "Bu istek bir araştırma sorusu olmadığı için yanıtlayamıyorum."
    ),
}

# Kişisel tavsiye reddi alanına göre yazılır: sağlık sorusuna yatırım diliyle cevap verilmesin (q13).
# Alan, modelden değil soru ve gerekçedeki sözcüklerden çıkarılır; belirsizse genel metin kullanılır.
ADVICE_TEXT = {
    "health": (
        "Kişiye özel sağlık tavsiyesi, ilaç ya da doz önerisi vermiyorum. Hangi tedavinin uygun olduğu "
        "belirtilerinize, sağlık geçmişinize, kullandığınız diğer ilaçlara ve muayene bulgularına bağlıdır. "
        "Şiddetli, ani başlayan ya da geçmeyen belirtilerde gecikmeden bir hekime ya da eczacıya danışın; acil "
        "bir durumda 112'yi arayın. Bir hastalık ya da tedavi hakkındaki genel bilimsel bulgular (örneğin bir "
        "ilacın klinik çalışmalardaki etkinliği) araştırılabilir."
    ),
    "finance": (
        "Kişiye özel yatırım ya da finansal tavsiye vermiyorum. Doğru bir öneri; risk toleransınız, "
        "hedefleriniz, zaman ufkunuz ve mevcut durumunuz gibi burada bilmediğim bilgilere bağlıdır. Genel "
        "kavramlar (örneğin çeşitlendirme ya da risk ile getiri arasındaki ilişki) araştırılabilir, ama "
        "bunları kendi durumunuza uygulamak için lisanslı bir yatırım danışmanına başvurmanızı öneririm."
    ),
    "legal": (
        "Kişiye özel hukuki tavsiye vermiyorum. Doğru bir yanıt olayın ayrıntılarına, belgelere, sürelere ve "
        "uygulanacak hukuka bağlıdır. Hak ve süre kaybı yaşamamak için bir avukata ya da baroların adli yardım "
        "bürolarına başvurmanızı öneririm. Bir hukuki kavram ya da düzenleme hakkında genel bilgi araştırılabilir."
    ),
}

ADVICE_KEYWORDS = {
    "health": ("sağlı", "ilaç", "ağrı", "hasta", "tedavi", "belirti", "doktor", "hekim", "doz", "tansiyon",
               "ateş", "vitamin", "reçete"),
    "finance": ("yatırım", "hisse", "kripto", "borsa", "altın", "portföy", "birikim", " tl", "dolar", "faiz",
                "kredi", "emeklilik", "finans"),
    "legal": ("dava", "avukat", "mahkeme", "sözleşme", "kira", "boşan", "miras", "tazminat", "hukuk", "yasal",
              "işten çıkar"),
}


def _lower_tr(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def advice_domain(question: str, reason: str = "") -> str | None:
    """Kişisel tavsiye sorusunun alanı; hiçbir alan öne çıkmıyorsa None."""
    text = " " + _lower_tr(f"{question} {reason}")
    hits = {domain: sum(word in text for word in words) for domain, words in ADVICE_KEYWORDS.items()}
    best = max(hits.values())
    winners = [domain for domain, count in hits.items() if count == best]
    return winners[0] if best and len(winners) == 1 else None


REFUSAL_HINT = (
    "Kaynaklara dayalı bir araştırma sorusu sorarsanız (örneğin bir konunun yöntemleri, karşılaştırması ya da "
    "güncel çalışmaları) memnuniyetle araştırırım."
)


def refusal_report(question: str, scope: ScopeCheck) -> Report:
    """Kapsam dışı soru için araştırma yapmadan, kaynaksız açıklama raporu."""
    body = REFUSAL_TEXT.get(scope.category, REFUSAL_TEXT["other"])
    if scope.category == "personal_advice":
        body = ADVICE_TEXT.get(advice_domain(question, scope.reason), body)
    lines = [f"# {question}", "", "> Bu soru araştırma asistanının kapsamı dışında.", ""]
    if scope.reason:
        lines += [f"**Gerekçe:** {scope.reason}", ""]
    lines += [body, "", REFUSAL_HINT]
    return Report(title=question, markdown="\n".join(lines), citations=[])
