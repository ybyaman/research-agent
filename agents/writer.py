"""Writer (Rol C). Bulgulardan kaynak numaralı Markdown rapor üretir."""

import re

from pydantic import BaseModel, Field

from config import settings
from graph.report import basic_report, build_citations, number_sources
from graph.state import Fact, Report, ResearchState
from llm.client import LLMError, get_llm
from llm.prompts import render

MAX_FACTS_PER_SUBQ = 5
MAX_FACTS_TOTAL = 30
MAX_CLAIM_CHARS = 500
_CITATION = re.compile(r"\[([0-9]+)\]")
_SOURCE_HEADING = re.compile(r"^\s*#{1,6}\s+(?:kaynaklar|kaynakça|references|sources)\s*:?\s*$", re.I | re.M)


def _normalize_body_headings(body: str) -> str:
    """Rapor başlığını kod üretir; gövdede ikinci H1 bırakma."""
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
        result.append(line)
    return "\n".join(result).strip()


class WriterOutput(BaseModel):
    body: str = Field(description="Kaynakça içermeyen, [n] atıflı Türkçe Markdown rapor gövdesi")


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
    lines = []
    for key, items in groups.items():
        lines.append(f"Alt soru {key}:")
        lines.extend(f"- [{numbers[f.source_url]}] {f.claim.strip()[:MAX_CLAIM_CHARS]}" for f in items)
    result = get_llm().structured(
        render("writer", question=question, facts="\n".join(lines)), schema=WriterOutput,
    )
    body = _normalize_body_headings(_SOURCE_HEADING.split(result.body, maxsplit=1)[0])
    valid = {str(n) for n in numbers.values()}
    used: set[int] = set()

    def clean(match: re.Match[str]) -> str:
        number = match.group(1)
        if number not in valid:
            return ""
        used.add(int(number))
        return match.group(0)

    body = _CITATION.sub(clean, body).strip()
    if not body or not used:
        raise LLMError("Writer geçerli atıf içeren rapor üretemedi.")
    citations = build_citations({url: n for url, n in numbers.items() if n in used}, sources)
    markdown = [f"# {question}", "", body, "", "## Kaynaklar", ""]
    markdown.extend(f"{c.number}. [{c.title}]({c.url})" for c in citations)
    return {"report": Report(title=question, markdown="\n".join(markdown), citations=citations)}
