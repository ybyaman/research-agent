"""Test setini çalıştırır, raporları ve run_finished.data'yı reports/ altına yazar.

Çalıştır: python -m eval.run_eval [--limit N]
Mock modda (varsayılan) ağ/Ollama gerekmez; gerçek ölçüm için .env içinde LLM_MODE=real.
"""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path
from typing import Any

from graph.events import RunEvent
from graph.runner import stream_research

ROOT = Path(__file__).resolve().parent.parent
CITATION_RE = re.compile(r"\[(\d+)\]")


def _citation_metrics(markdown: str, citations: list[dict[str, Any]]) -> dict[str, int]:
    refs = [int(n) for n in CITATION_RE.findall(markdown)]
    valid = {int(c["number"]) for c in citations}
    used = set(refs)
    return {
        "citation_count": len(citations),
        "citation_ref_count": len(refs),
        "invalid_citation_count": sum(1 for n in refs if n not in valid),
        "unused_citation_count": sum(1 for n in valid if n not in used),
    }


def _run_one(item: dict[str, Any]) -> dict[str, Any]:
    finished: RunEvent | None = None
    for event in stream_research(item["question"]):
        if event.kind == "run_finished":
            finished = event
    if finished is None:
        raise RuntimeError(f"{item['id']} için run_finished olayı gelmedi")

    data = finished.data
    report = data.get("report") or {}
    markdown = report.get("markdown", "")
    citations = report.get("citations", [])
    llm = data.get("llm", {})
    prompt_tokens = int(llm.get("prompt_tokens", 0))
    output_tokens = int(llm.get("output_tokens", 0))

    metrics = {
        "duration_s": round(finished.elapsed, 3),
        "rounds": data.get("rounds"),
        "source_count": data.get("source_count"),
        "fact_count": data.get("fact_count"),
        "error_count": data.get("error_count"),
        **_citation_metrics(markdown, citations),
        "llm_calls": llm.get("calls", 0),
        "llm_embed_calls": llm.get("embed_calls", 0),
        "llm_failed_calls": llm.get("failed_calls", 0),
        "prompt_tokens": prompt_tokens,
        "output_tokens": output_tokens,
        "total_tokens": prompt_tokens + output_tokens,
        "llm_seconds": llm.get("seconds", 0.0),
        "llm_wait_seconds": llm.get("wait_seconds", 0.0),
    }
    return {"item": item, "report_markdown": markdown, "run_finished": data, "metrics": metrics}


def main() -> None:
    parser = argparse.ArgumentParser(description="Eval test setini çalıştırır")
    parser.add_argument("--limit", type=int, default=None, help="Yalnızca ilk N soruyu çalıştır (duman testi)")
    args = parser.parse_args()

    questions = json.loads((ROOT / "eval" / "questions.json").read_text(encoding="utf-8"))
    if args.limit is not None:
        questions = questions[: args.limit]

    out_dir = ROOT / "reports"
    out_dir.mkdir(exist_ok=True)
    results = []
    wall_t0 = time.perf_counter()

    for item in questions:
        t0 = time.perf_counter()
        result = _run_one(item)
        result["wall_s"] = round(time.perf_counter() - t0, 3)
        results.append(result)

        qid = item["id"]
        (out_dir / f"{qid}.md").write_text(result["report_markdown"], encoding="utf-8")
        payload = {
            "id": qid,
            "type": item.get("type"),
            "in_scope": item.get("in_scope"),
            "question": item["question"],
            "expected_points": item.get("expected_points", []),
            "metrics": result["metrics"],
            "wall_s": result["wall_s"],
            "run_finished": result["run_finished"],
        }
        (out_dir / f"{qid}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        m = result["metrics"]
        print(f"{qid}: tur={m['rounds']} kaynak={m['source_count']} bulgu={m['fact_count']} "
              f"atıf={m['citation_count']} geçersiz_atıf={m['invalid_citation_count']} "
              f"süre={m['duration_s']}s token={m['total_tokens']}")

    summary = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "question_count": len(results),
        "wall_s": round(time.perf_counter() - wall_t0, 3),
        "totals": {
            "source_count": sum(r["metrics"]["source_count"] or 0 for r in results),
            "fact_count": sum(r["metrics"]["fact_count"] or 0 for r in results),
            "invalid_citation_count": sum(r["metrics"]["invalid_citation_count"] for r in results),
            "error_count": sum(r["metrics"]["error_count"] or 0 for r in results),
            "total_tokens": sum(r["metrics"]["total_tokens"] for r in results),
        },
        "results": [
            {"id": r["item"]["id"], "metrics": r["metrics"], "wall_s": r["wall_s"]}
            for r in results
        ],
    }
    summary_path = out_dir / "summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Özet: {summary_path}")


if __name__ == "__main__":
    main()
