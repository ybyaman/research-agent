"""Kapsam puanını elle toplar: beklenen noktalar 0-2 puanlanır.

Akış:
1) python -m eval.score_coverage template
   -> reports/coverage_scores.json şablonu oluşturur.
2) Şablondaki her expected point için score alanına 0, 1 veya 2 yaz.
3) python -m eval.score_coverage summarize
   -> reports/coverage_summary.json yazar ve tablo basar.

Puanlama: 0 = hiç yok, 1 = kısmen var, 2 = tam karşılıyor.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCORES_VERSION = 1
VALID_SCORES = (0, 1, 2)
SCALE = {"0": "yok", "1": "kısmen", "2": "tam"}
INSTRUCTIONS = (
    "Her expected_points öğesinin score alanına 0, 1 veya 2 yaz. "
    "0 = beklenen nokta raporda yok, 1 = kısmen karşılanıyor, 2 = tam karşılanıyor. "
    "Boş/null puanlar 0 sayılır ve points_unscored alanında raporlanır."
)


def _load_questions() -> list[dict[str, Any]]:
    return json.loads((ROOT / "eval" / "questions.json").read_text(encoding="utf-8"))


def _template_item(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": item["id"],
        "type": item.get("type"),
        "question": item.get("question", ""),
        "in_scope": item.get("in_scope"),
        "report": f"{item['id']}.md",
        "expected_points": [
            {"index": index, "point": point, "score": None}
            for index, point in enumerate(item.get("expected_points", []))
        ],
    }


def build_template(questions: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "version": SCORES_VERSION,
        "scale": SCALE,
        "instructions": INSTRUCTIONS,
        "items": [_template_item(item) for item in questions],
    }


def write_template(out_path: Path, questions: list[dict[str, Any]] | None = None) -> Path:
    payload = build_template(_load_questions() if questions is None else questions)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path


def _score_value(value: Any, where: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or value not in VALID_SCORES:
        raise ValueError(f"{where}: score 0, 1, 2 veya null olmalı")
    return int(value)


def _normalize_point(point: Any, where: str) -> dict[str, Any]:
    if not isinstance(point, dict):
        raise ValueError(f"{where}: expected_points öğesi nesne olmalı")
    return {
        "index": point.get("index"),
        "point": point.get("point", point.get("text", "")),
        "score": _score_value(point.get("score"), f"{where}.score"),
    }


def _scope_key(value: Any) -> str:
    if value is True:
        return "in_scope"
    if value is False:
        return "out_of_scope"
    return "unknown"


def _summarize_item(raw_item: Any) -> dict[str, Any]:
    if not isinstance(raw_item, dict):
        raise ValueError("items öğesi nesne olmalı")
    qid = str(raw_item.get("id") or "?")
    raw_points = raw_item.get("expected_points") or []
    if not isinstance(raw_points, list):
        raise ValueError(f"{qid}: expected_points liste olmalı")

    points = [
        _normalize_point(point, f"{qid}.expected_points[{index}]")
        for index, point in enumerate(raw_points)
    ]
    scores = [point["score"] for point in points]
    scored = [score for score in scores if score is not None]
    effective = [score if score is not None else 0 for score in scores]
    total = len(points)
    score_sum = sum(effective)
    coverage_score = round(score_sum / total, 3) if total else None

    return {
        "id": qid,
        "type": raw_item.get("type"),
        "in_scope": raw_item.get("in_scope"),
        "question": raw_item.get("question", ""),
        "points_total": total,
        "points_scored": len(scored),
        "points_unscored": total - len(scored),
        "full_points": sum(1 for score in effective if score == 2),
        "partial_points": sum(1 for score in effective if score == 1),
        "zero_points": sum(1 for score in scores if score == 0),
        "unscored_points": sum(1 for score in scores if score is None),
        "score_sum": score_sum,
        "max_score": 2 * total,
        "coverage_score": coverage_score,
        "coverage_pct": round(coverage_score / 2 * 100, 1) if coverage_score is not None else None,
        "point_scores": scores,
    }


def _aggregate(items: list[dict[str, Any]]) -> dict[str, Any]:
    coverage_scores = [item["coverage_score"] for item in items if item["coverage_score"] is not None]
    mean_score = round(sum(coverage_scores) / len(coverage_scores), 3) if coverage_scores else None
    return {
        "count": len(items),
        "ids": [item["id"] for item in items],
        "points_total": sum(item["points_total"] for item in items),
        "points_scored": sum(item["points_scored"] for item in items),
        "points_unscored": sum(item["points_unscored"] for item in items),
        "score_sum": sum(item["score_sum"] for item in items),
        "max_score": sum(item["max_score"] for item in items),
        "coverage_score": mean_score,
        "coverage_pct": round(mean_score / 2 * 100, 1) if mean_score is not None else None,
    }


def summarize_scores(payload: dict[str, Any]) -> dict[str, Any]:
    items = payload.get("items") or []
    if not isinstance(items, list):
        raise ValueError("items liste olmalı")

    summaries = [_summarize_item(item) for item in items]
    by_scope: dict[str, list[dict[str, Any]]] = {}
    for item in summaries:
        by_scope.setdefault(_scope_key(item.get("in_scope")), []).append(item)

    summary = _aggregate(summaries)
    summary.update({
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "version": SCORES_VERSION,
        "scale": SCALE,
        "question_count": len(summaries),
        "items_with_unscored_points": sum(1 for item in summaries if item["points_unscored"]),
        "by_scope": {key: _aggregate(group) for key, group in by_scope.items()},
        "items": summaries,
    })
    return summary


def _format_score(value: float | None) -> str:
    return f"{value:.2f}" if value is not None else "-"


def _format_pct(value: float | None) -> str:
    return f"{value:.1f}" if value is not None else "-"


def _scope_label(value: Any) -> str:
    return {True: "evet", False: "hayır"}.get(value, "?")


def _print_table(summary: dict[str, Any]) -> None:
    print("Kapsam puanı özeti (0-2)")
    print(f"{'id':<4} {'tip':<20} {'kapsam':<7} {'puan':>5} {'%':>6} {'puanlanan':>10}")
    for item in summary["items"]:
        print(
            f"{item['id']:<4} {str(item.get('type') or '-'):<20} {_scope_label(item.get('in_scope')):<7} "
            f"{_format_score(item['coverage_score']):>5} {_format_pct(item['coverage_pct']):>6} "
            f"{item['points_scored']}/{item['points_total']}"
        )
    print(
        f"Genel: {_format_score(summary.get('coverage_score'))} "
        f"({_format_pct(summary.get('coverage_pct'))}%) | "
        f"puanlanan nokta: {summary['points_scored']}/{summary['points_total']}"
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Kapsam puanını elle toplar")
    subparsers = parser.add_subparsers(dest="command", required=True)

    template_parser = subparsers.add_parser("template", help="Puanlama şablonu oluşturur")
    template_parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "reports" / "coverage_scores.json",
        help="Şablonun yazılacağı JSON dosyası",
    )

    summarize_parser = subparsers.add_parser("summarize", help="Doldurulmuş puanları özetler")
    summarize_parser.add_argument(
        "--scores",
        type=Path,
        default=ROOT / "reports" / "coverage_scores.json",
        help="Doldurulmuş coverage_scores.json dosyası",
    )
    summarize_parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Özet JSON'unun yazılacağı dosya (varsayılan: scores dosyasının yanında coverage_summary.json)",
    )

    args = parser.parse_args(argv)
    if args.command == "template":
        out_path = write_template(args.out)
        print(f"Şablon: {out_path}")
        return

    payload = json.loads(args.scores.read_text(encoding="utf-8"))
    summary = summarize_scores(payload)
    out_path = args.out or args.scores.with_name("coverage_summary.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    _print_table(summary)
    print(f"Özet: {out_path}")


if __name__ == "__main__":
    main()
