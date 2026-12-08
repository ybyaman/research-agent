"""Farklı ayarlarla üretilmiş eval raporlarını tek tabloda karşılaştırır.

Çalıştır:
    python -m eval.compare_runs reports/modelA reports/modelB
    python -m eval.compare_runs --per-question --metric coverage_score reports/a reports/b

Her argüman run_eval'in yazdığı summary.json dosyasını veya summary.json içeren
bir rapor dizinini işaret eder. Aynı dizinde coverage_summary.json varsa kapsam
puanı sütunları da eklenir.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _summary_path(arg: str) -> tuple[str, Path]:
    path = Path(arg)
    if path.is_dir() or (path.suffix == "" and path.name != "summary.json"):
        return path.name, path / "summary.json"
    if path.name == "summary.json":
        return path.parent.name, path
    return path.stem, path


def _load_coverage(run_dir: Path) -> tuple[dict[str, Any] | None, dict[str, dict[str, Any]]]:
    path = run_dir / "coverage_summary.json"
    if not path.exists():
        return None, {}
    payload = _read_json(path)
    items = {str(item.get("id")): item for item in payload.get("items", []) if item.get("id")}
    return payload, items


def _load_run(arg: str) -> dict[str, Any]:
    label, summary_path = _summary_path(arg)
    if not summary_path.exists():
        raise FileNotFoundError(f"summary.json bulunamadı: {summary_path}")
    summary = _read_json(summary_path)
    coverage, coverage_items = _load_coverage(summary_path.parent)
    return {
        "label": label,
        "path": str(summary_path.parent),
        "summary": summary,
        "coverage": coverage,
        "coverage_items": coverage_items,
    }


def _config(summary: dict[str, Any]) -> dict[str, Any]:
    return summary.get("config") or {}


def _totals(summary: dict[str, Any]) -> dict[str, Any]:
    return summary.get("totals") or {}


def _avg_question_s(summary: dict[str, Any]) -> float | None:
    count = summary.get("question_count") or 0
    wall_s = summary.get("wall_s")
    if not count or wall_s is None:
        return None
    return round(wall_s / count, 3)


def _coverage_points(coverage: dict[str, Any] | None) -> tuple[Any, Any]:
    if not coverage:
        return None, None
    scored = coverage.get("points_scored")
    total = coverage.get("points_total")
    if scored is None or total is None:
        return None, None
    return scored, total


def _run_row(run: dict[str, Any]) -> dict[str, Any]:
    summary = run["summary"]
    config = _config(summary)
    totals = _totals(summary)
    coverage = run.get("coverage")
    points_scored, points_total = _coverage_points(coverage)
    return {
        "run": run["label"],
        "mode": config.get("llm_mode"),
        "model": config.get("llm_model"),
        "embed_model": config.get("embed_model"),
        "max_rounds": config.get("max_rounds"),
        "max_subquestions": config.get("max_subquestions"),
        "sources_per_question": config.get("sources_per_question"),
        "search_cache": config.get("search_cache"),
        "question_count": summary.get("question_count"),
        "failed_count": summary.get("failed_count"),
        "scope_mismatch_count": summary.get("scope_mismatch_count"),
        "wall_s": summary.get("wall_s"),
        "avg_question_s": _avg_question_s(summary),
        "source_count": totals.get("source_count"),
        "fact_count": totals.get("fact_count"),
        "invalid_citation_count": totals.get("invalid_citation_count"),
        "error_count": totals.get("error_count"),
        "total_tokens": totals.get("total_tokens"),
        "coverage_score": coverage.get("coverage_score") if coverage else None,
        "coverage_pct": coverage.get("coverage_pct") if coverage else None,
        "coverage_points_scored": points_scored,
        "coverage_points_total": points_total,
    }


def _result_ids(run: dict[str, Any]) -> list[str]:
    return [
        str(item.get("id"))
        for item in run["summary"].get("results", [])
        if item.get("id")
    ]


def _question_ids(runs: list[dict[str, Any]]) -> list[str]:
    ids = _result_ids(runs[0])
    for run in runs[1:]:
        present = set(_result_ids(run))
        ids = [qid for qid in ids if qid in present]
    return ids


def _find_result(run: dict[str, Any], qid: str) -> dict[str, Any] | None:
    for item in run["summary"].get("results", []):
        if str(item.get("id")) == qid:
            return item
    return None


def _question_metric(run: dict[str, Any], qid: str, metric: str) -> Any:
    if metric.startswith("coverage_"):
        item = run["coverage_items"].get(qid)
        return item.get(metric) if item else None
    result = _find_result(run, qid)
    if result is None:
        return None
    if metric == "error":
        return result.get("error")
    if metric == "wall_s":
        return result.get("wall_s")
    metrics = result.get("metrics") or {}
    return metrics.get(metric)


def _default_metric(runs: list[dict[str, Any]]) -> str:
    if any(run["coverage_items"] for run in runs):
        return "coverage_score"
    return "total_tokens"


def compare_reports(
    run_args: list[str],
    *,
    per_question: bool = False,
    metric: str | None = None,
) -> dict[str, Any]:
    runs = [_load_run(arg) for arg in run_args]
    if not runs:
        raise ValueError("En az bir rapor dizini verilmelidir")

    metric = metric or _default_metric(runs)
    result: dict[str, Any] = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "runs": [_run_row(run) for run in runs],
        "per_question": None,
    }
    if not per_question:
        return result

    rows = []
    for qid in _question_ids(runs):
        row: dict[str, Any] = {"question": qid}
        for run in runs:
            row[run["label"]] = _question_metric(run, qid, metric)
        rows.append(row)
    result["per_question"] = {"metric": metric, "rows": rows}
    return result


def _fmt(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "evet" if value else "hayır"
    if isinstance(value, float):
        return f"{value:.2f}".rstrip("0").rstrip(".") if value % 1 else str(int(value))
    return str(value)


def _md_table(headers: list[str], rows: list[list[str]]) -> str:
    widths = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))
    lines = [
        "| " + " | ".join(header.ljust(widths[i]) for i, header in enumerate(headers)) + " |",
        "|" + "|".join("-" * (width + 2) for width in widths) + "|",
    ]
    for row in rows:
        lines.append("| " + " | ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)) + " |")
    return "\n".join(lines)


def _coverage_points_cell(row: dict[str, Any]) -> str:
    scored = row.get("coverage_points_scored")
    total = row.get("coverage_points_total")
    if scored is None or total is None:
        return "-"
    return f"{scored}/{total}"


def _run_markdown(comparison: dict[str, Any]) -> str:
    headers = [
        "run", "mode", "model", "max_rounds", "max_subquestions", "sources",
        "soru", "hata", "kapsam_fark", "kaynak", "bulgu", "geçersiz_atıf", "hata_sayısı",
        "token", "süre", "ort_soru", "kapsam_puanı", "kapsam_%", "puanlanan",
    ]
    key_by_header = {
        "run": "run",
        "mode": "mode",
        "model": "model",
        "max_rounds": "max_rounds",
        "max_subquestions": "max_subquestions",
        "sources": "sources_per_question",
        "soru": "question_count",
        "hata": "failed_count",
        "kapsam_fark": "scope_mismatch_count",
        "kaynak": "source_count",
        "bulgu": "fact_count",
        "geçersiz_atıf": "invalid_citation_count",
        "hata_sayısı": "error_count",
        "token": "total_tokens",
        "süre": "wall_s",
        "ort_soru": "avg_question_s",
        "kapsam_puanı": "coverage_score",
        "kapsam_%": "coverage_pct",
        "puanlanan": "coverage_points",
    }
    rows = []
    for row in comparison["runs"]:
        cells = []
        for header in headers:
            key = key_by_header[header]
            value = _coverage_points_cell(row) if key == "coverage_points" else row.get(key)
            cells.append(_fmt(value))
        rows.append(cells)
    return _md_table(headers, rows)


def _question_markdown(comparison: dict[str, Any]) -> str:
    per_question = comparison.get("per_question")
    if not per_question:
        return ""
    labels = [row["run"] for row in comparison["runs"]]
    rows = [[row["question"], *[_fmt(row.get(label)) for label in labels]] for row in per_question["rows"]]
    return _md_table(["soru", *labels], rows)


def to_markdown(comparison: dict[str, Any]) -> str:
    parts = [_run_markdown(comparison)]
    question_table = _question_markdown(comparison)
    if question_table:
        parts.append(f"Soru bazlı `{comparison['per_question']['metric']}`:\n\n{question_table}")
    return "\n\n".join(parts)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Farklı ayarlarla üretilmiş eval raporlarını karşılaştırır")
    parser.add_argument("runs", nargs="+", help="summary.json veya rapor dizini")
    parser.add_argument("--per-question", action="store_true", help="Soru bazlı metrik tablosu da üret")
    parser.add_argument("--metric", default=None, help="Soru bazlı metrik (varsayılan: coverage_score/total_tokens)")
    parser.add_argument("--out", type=Path, default=None, help="Karşılaştırma JSON'unu yazacağı dosya")
    args = parser.parse_args(argv)

    comparison = compare_reports(args.runs, per_question=args.per_question, metric=args.metric)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(comparison, ensure_ascii=False, indent=2), encoding="utf-8")
    print(to_markdown(comparison))
    if args.out:
        print(f"JSON: {args.out}")


if __name__ == "__main__":
    main()
