"""Test setini çalıştırır, raporları ve run_finished.data'yı reports/ altına yazar.

Çalıştır: python -m eval.run_eval [--limit N] [--reports-dir PATH]
Mock modda (varsayılan) ağ/Ollama gerekmez; gerçek ölçüm için .env içinde LLM_MODE=real.
"""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path
from typing import Any

from config import settings
from graph.events import RunEvent
from graph.runner import stream_research

ROOT = Path(__file__).resolve().parent.parent
CITATION_RE = re.compile(r"\[(\d+)\]")
SOURCES_HEADER = "## Kaynaklar"
NUMERIC_METRIC_KEYS = (
    "rounds",
    "source_count",
    "fact_count",
    "error_count",
    "citation_count",
    "citation_ref_count",
    "invalid_citation_count",
    "unused_citation_count",
    "llm_calls",
    "llm_embed_calls",
    "llm_failed_calls",
    "prompt_tokens",
    "output_tokens",
    "total_tokens",
    "llm_seconds",
    "llm_wait_seconds",
)
EVAL_CONFIG_KEYS = (
    "llm_mode",
    "llm_model",
    "embed_model",
    "llm_timeout",
    "max_concurrency",
    "llm_max_parallel",
    "reader_top_chunks",
    "reader_chunk_size",
    "reader_chunk_overlap",
    "max_rounds",
    "max_subquestions",
    "sources_per_question",
    "search_cache",
    "search_cache_ttl_hours",
)


def _config_snapshot() -> dict[str, Any]:
    return {key: getattr(settings, key) for key in EVAL_CONFIG_KEYS}


def _citation_metrics(markdown: str, citations: list[dict[str, Any]]) -> dict[str, int]:
    body = markdown.split(SOURCES_HEADER, 1)[0]
    refs = [int(n) for n in CITATION_RE.findall(body)]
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
        "in_scope": data.get("in_scope"),
        "expected_in_scope": item.get("in_scope"),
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


def _failed_result(item: dict[str, Any], exc: Exception) -> dict[str, Any]:
    return {
        "item": item,
        "report_markdown": "",
        "run_finished": {},
        "metrics": {"expected_in_scope": item.get("in_scope")},
        "error": f"{type(exc).__name__}: {exc}",
    }


def _scope_summary(results: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    scopes: dict[str, dict[str, Any]] = {}
    for result in results:
        key = "in_scope" if result["item"].get("in_scope") else "out_of_scope"
        entry = scopes.setdefault(key, {
            "count": 0,
            "failed_count": 0,
            "ids": [],
            "source_count": 0,
            "fact_count": 0,
            "invalid_citation_count": 0,
            "error_count": 0,
            "total_tokens": 0,
        })
        metrics = result["metrics"]
        entry["count"] += 1
        entry["failed_count"] += int(bool(result.get("error")))
        entry["ids"].append(result["item"]["id"])
        entry["source_count"] += metrics.get("source_count") or 0
        entry["fact_count"] += metrics.get("fact_count") or 0
        entry["invalid_citation_count"] += metrics.get("invalid_citation_count") or 0
        entry["error_count"] += metrics.get("error_count") or 0
        entry["total_tokens"] += metrics.get("total_tokens") or 0
    return scopes


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Eval test setini çalıştırır")
    parser.add_argument("--limit", type=int, default=None, help="Yalnızca ilk N soruyu çalıştır (duman testi)")
    parser.add_argument("--reports-dir", type=Path, default=None, help="Raporların yazılacağı klasör")
    args = parser.parse_args(argv)

    questions = json.loads((ROOT / "eval" / "questions.json").read_text(encoding="utf-8"))
    if args.limit is not None:
        questions = questions[: args.limit]

    out_dir = args.reports_dir or (ROOT / "reports")
    out_dir.mkdir(parents=True, exist_ok=True)
    results = []
    wall_t0 = time.perf_counter()

    for item in questions:
        t0 = time.perf_counter()
        try:
            result = _run_one(item)
        except Exception as exc:
            result = _failed_result(item, exc)
        result["wall_s"] = round(time.perf_counter() - t0, 3)

        metrics = result.setdefault("metrics", {})
        for key in NUMERIC_METRIC_KEYS:
            metrics.setdefault(key, 0)
        metrics.setdefault("duration_s", result["wall_s"])
        metrics["expected_in_scope"] = item.get("in_scope")
        metrics.setdefault("in_scope", None)
        results.append(result)

        qid = item["id"]
        (out_dir / f"{qid}.md").write_text(result["report_markdown"], encoding="utf-8")
        payload = {
            "id": qid,
            "type": item.get("type"),
            "in_scope": item.get("in_scope"),
            "question": item["question"],
            "expected_points": item.get("expected_points", []),
            "error": result.get("error"),
            "metrics": result["metrics"],
            "wall_s": result["wall_s"],
            "run_finished": result["run_finished"],
        }
        (out_dir / f"{qid}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        if result.get("error"):
            print(f"{qid}: HATA {result['error']} süre={result['wall_s']}s")
            continue
        m = result["metrics"]
        print(f"{qid}: tur={m['rounds']} kaynak={m['source_count']} bulgu={m['fact_count']} "
              f"atıf={m['citation_count']} geçersiz_atıf={m['invalid_citation_count']} "
              f"süre={m['duration_s']}s token={m['total_tokens']}")

    summary = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "config": _config_snapshot(),
        "question_count": len(results),
        "failed_count": sum(1 for r in results if r.get("error")),
        "scope_mismatch_count": sum(
            1 for r in results
            if r["metrics"].get("expected_in_scope") is not None
            and r["metrics"].get("in_scope") is not None
            and bool(r["metrics"]["expected_in_scope"]) != bool(r["metrics"]["in_scope"])
        ),
        "wall_s": round(time.perf_counter() - wall_t0, 3),
        "totals": {
            "source_count": sum(r["metrics"].get("source_count") or 0 for r in results),
            "fact_count": sum(r["metrics"].get("fact_count") or 0 for r in results),
            "invalid_citation_count": sum(r["metrics"].get("invalid_citation_count") or 0 for r in results),
            "error_count": sum(r["metrics"].get("error_count") or 0 for r in results),
            "total_tokens": sum(r["metrics"].get("total_tokens") or 0 for r in results),
        },
        "by_scope": _scope_summary(results),
        "results": [
            {
                "id": r["item"]["id"],
                "type": r["item"].get("type"),
                "in_scope": r["item"].get("in_scope"),
                "run_in_scope": r["metrics"].get("in_scope"),
                "error": r.get("error"),
                "metrics": r["metrics"],
                "wall_s": r["wall_s"],
            }
            for r in results
        ],
    }
    summary_path = out_dir / "summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Özet: {summary_path}")


if __name__ == "__main__":
    main()
