"""Writer (Rol C). Bulgulardan kaynak numaralı Markdown rapor üretir."""

import logging
import re

from markdown_it import MarkdownIt
from pydantic import BaseModel, Field

from config import settings
from graph.report import basic_report, build_citations, number_sources
from graph.state import Fact, Report, ResearchState
from llm.client import LLMError, get_llm
from llm.prompts import render

logger = logging.getLogger(__name__)

MAX_FACTS_PER_SUBQ = 5
MAX_FACTS_TOTAL = 30
MAX_CLAIM_CHARS = 500
_CITATION = re.compile(r"\[([0-9]+)\]")
_SOURCE_HEADING = re.compile(r"^\s*#{1,6}\s+(?:kaynaklar|kaynakça|references|sources)\s*:?\s*$", re.I | re.M)

_TECH_HEADING = re.compile(
    r"^ {0,3}(#{2,6})[ \t]+(?:alt[ \t]+soru[ \t]+)?(r\d+q\d+)\b"
    r"(?:[ \t]*[:–—-][ \t]*|[ \t]+|$)(.*)$", re.I,
)


def _normalize_body_headings(body: str, titles: dict[str, str] | None = None) -> str:
    """İkinci H1 ve teknik alt soru başlıklarını kod bloğu dışında temizle."""
    lines = body.strip().splitlines()
    result: list[str] = []
    fence: tuple[str, int] | None = None
    for line in lines:
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if marker:
            token, rest = marker.groups()
            if fence is None:
                fence = (token[0], len(token))
            elif token[0] == fence[0] and len(token) >= fence[1] and not rest.strip():
                fence = None
            result.append(line)
            continue
        heading = re.match(r"^ {0,3}#(?:[ \t]+|$)", line) if fence is None else None
        if heading:
            if not any(item.strip() for item in result) and not _CITATION.search(line):
                continue  # Modelin gövde başına eklediği gereksiz ana başlık.
            line = "## " + line[heading.end():]
        technical = _TECH_HEADING.match(line) if fence is None else None
        if technical:
            level, key, label = technical.groups()
            label = label.strip()
            if not label or _CITATION.fullmatch(label):
                title = (titles or {}).get(key.lower(), "Bulgular")
                label = f"{title} {label}".strip()
            line = f"{level} {label}"
        result.append(line)
    return "\n".join(result).strip()


def _group_titles(state: ResearchState, groups: dict[str, list[Fact]]) -> dict[str, str]:
    # State yalnızca son turun planını tutar; önceki turlar için güvenli bir başlık kullan.
    plan = state.get("plan")
    known = {q.id.lower(): " ".join(q.text.split()) for q in plan.sub_questions} if plan else {}
    return {
        key.lower(): known.get(key.lower()) or f"Bulgular — Grup {index}"
        for index, key in enumerate(groups, 1)
    }


def _warn_repetition(body: str) -> None:
    """Tanısal uyarı: cümleleri veya atıfları otomatik silme/değiştirme."""
    section = ""
    summary: set[str] = set()
    conclusion: set[str] = set()
    repeated_prefix = False
    tokens = MarkdownIt().parse(body)
    for index, token in enumerate(tokens[:-1]):
        if token.type == "heading_open":
            section = tokens[index + 1].content.strip().casefold()
        elif token.type == "paragraph_open":
            paragraph = " ".join(tokens[index + 1].content.split())
            sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", paragraph) if part.strip()]
            if section == "özet":
                summary.update(sentences)
            elif section == "sonuç":
                conclusion.update(sentences)
            # Yalnızca kaba bir belirti: üç ardışık cümle aynı sözcükle başlıyor.
            starts = [sentence.split()[0].casefold() for sentence in sentences]
            if any(a == b == c for a, b, c in zip(starts, starts[1:], starts[2:], strict=False)):
                repeated_prefix = True
    if summary & conclusion:
        logger.warning("Writer: özet ve sonuç arasında birebir cümle tekrarı var.")
    if repeated_prefix:
        logger.warning("Writer: aynı sözcükle başlayan ardışık cümleler var; sentez incelenmeli.")


class WriterOutput(BaseModel):
    body: str = Field(description="Kaynakça içermeyen, [n] atıflı Türkçe Markdown rapor gövdesi")


def _citation_reminder(numbers: list[int]) -> str:
    allowed = ", ".join(f"[{n}]" for n in numbers)
    return (
        "\n\nÖNEMLİ: Önceki yanıtında hiç kaynak numarası yoktu. Her cümlenin sonuna, onu destekleyen "
        f"bulgunun numarasını köşeli parantezle yaz. Kullanabileceğin numaralar: {allowed}. "
        'Örnek: "Yöntem yanıltıcı atıfları azaltır [2]."'
    )


def _write(prompt: str, valid: set[str], titles: dict[str, str]) -> tuple[str, set[int]]:
    """Modelden gövdeyi al, kaynakçayı at, geçersiz [n]'leri sil; gövdeyi ve kullanılan numaraları döndür."""
    result = get_llm().structured(prompt, schema=WriterOutput)
    body = _normalize_body_headings(_SOURCE_HEADING.split(result.body, maxsplit=1)[0], titles)
    used: set[int] = set()

    def clean(match: re.Match[str]) -> str:
        number = match.group(1)
        if number not in valid:
            return ""
        used.add(int(number))
        return match.group(0)

    return _CITATION.sub(clean, body).strip(), used


def _select_facts(facts: list[Fact]) -> dict[str, list[Fact]]:
    groups: dict[str, list[Fact]] = {}
    for fact in facts:
        if fact.claim.strip():
            groups.setdefault(fact.sub_question_id, []).append(fact)
    # Gruplar arasında sırayla seçim: önceki turlar da temsil edilsin.
    ranked = {key: sorted(items, key=lambda f: f.confidence, reverse=True) for key, items in groups.items()}
    selected: dict[str, list[Fact]] = {}
    count = 0
    for index in range(MAX_FACTS_PER_SUBQ):
        for key, items in ranked.items():
            if index < len(items):
                selected.setdefault(key, []).append(items[index])
                count += 1
                if count >= MAX_FACTS_TOTAL:
                    return selected
    return selected


def run(state: ResearchState) -> dict:
    question = state["question"]
    facts = state.get("facts", [])
    sources = state.get("sources", [])
    if settings.is_mock:
        return {"report": basic_report(question, facts, sources)}

    # Reader sözleşmesi: her bulgu mevcut bir Source URL'sine bağlıdır.
    urls = {source.url for source in sources}
    groups = _select_facts([fact for fact in facts if fact.source_url in urls])
    selected = [fact for items in groups.values() for fact in items]
    if not selected:
        return {"report": basic_report(question, [], sources)}

    numbers = number_sources(selected)
    titles = _group_titles(state, groups)
    lines = []
    for key, items in groups.items():
        lines.append(f"Konu: {titles[key.lower()]}")
        # Aynı kaynaklı kanıtları bitişik ver; seçim ve atıf numaraları değişmez.
        ordered = sorted(items, key=lambda fact: numbers[fact.source_url])
        lines.extend(f"- [{numbers[f.source_url]}] {f.claim.strip()[:MAX_CLAIM_CHARS]}" for f in ordered)
    prompt = render("writer", question=question, facts="\n".join(lines))
    valid = {str(n) for n in numbers.values()}
    body, used = _write(prompt, valid, titles)
    if not used:
        # Model bazen atıfsız düz metin yazıyor (q3'te iki kez görüldü). Bir kez, numaraları
        # hatırlatarak tekrar dene; yine atıf yoksa hata yükselt, resilience yedek raporu yazar.
        body, used = _write(prompt + _citation_reminder(sorted(numbers.values())), valid, titles)
    if not body or not used:
        raise LLMError("Writer geçerli atıf içeren rapor üretemedi.")
    _warn_repetition(body)
    citations = build_citations({url: n for url, n in numbers.items() if n in used}, sources)
    markdown = [f"# {question}", "", body, "", "## Kaynaklar", ""]
    markdown.extend(f"{c.number}. [{c.title}]({c.url})" for c in citations)
    return {"report": Report(title=question, markdown="\n".join(markdown), citations=citations)}
