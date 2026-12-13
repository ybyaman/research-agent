"""Kaydedilmiş bir çalışmayı (logs/<run_id>.jsonl) arayüzde yeniden göstermek için okur."""

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class SavedRun:
    question: str = ""
    sources: list[dict] = field(default_factory=list)
    report_markdown: str | None = None
    skipped: int = 0


def load_run(path: Path) -> SavedRun:
    """Soruyu, Searcher kaynaklarını (adrese göre tekil) ve Writer raporunu çıkarır; bozuk satırları sayar."""
    run = SavedRun()
    seen_urls: set[str] = set()
    with path.open(encoding="utf-8", errors="replace") as log:
        for line in log:
            if not line.strip():
                continue
            try:
                record = json.loads(line)
                node = record["node"]
                output = record["output"]
                if not isinstance(node, str) or not isinstance(output, dict):
                    raise ValueError("Geçersiz ajan kaydı")
            except (KeyError, TypeError, ValueError):
                run.skipped += 1
                continue
            if not run.question and isinstance(record.get("question"), str):
                run.question = " ".join(record["question"].split())
            if node == "searcher":
                for source in output.get("sources") or []:
                    if not isinstance(source, dict):
                        continue
                    url, title = source.get("url"), source.get("title")
                    if not isinstance(url, str) or not isinstance(title, str) or url in seen_urls:
                        continue
                    seen_urls.add(url)
                    run.sources.append({"url": url, "title": title, "kind": str(source.get("kind", ""))})
            elif node == "writer":
                report = output.get("report")
                if isinstance(report, dict) and isinstance(report.get("markdown"), str) and report["markdown"].strip():
                    run.report_markdown = report["markdown"]
    return run
