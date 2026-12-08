import json

import pytest

from eval.compare_runs import compare_reports, to_markdown


def _write_run(
    tmp_path,
    name: str,
    *,
    model: str,
    max_rounds: int,
    token_start: int = 100,
    with_coverage: bool = False,
    coverage_scores: dict[str, float] | None = None,
):
    run_dir = tmp_path / name
    run_dir.mkdir()
    question_ids = ["q1", "q2"]
    results = []
    total_tokens = 0
    for index, qid in enumerate(question_ids):
        tokens = token_start + index
        total_tokens += tokens
        results.append(
            {
                "id": qid,
                "type": "comparison",
                "in_scope": True,
                "run_in_scope": True,
                "error": None,
                "metrics": {
                    "rounds": 1,
                    "source_count": 2,
                    "fact_count": 3,
                    "invalid_citation_count": 0,
                    "error_count": 0,
                    "total_tokens": tokens,
                    "duration_s": 1.0,
                },
                "wall_s": 1.0,
            }
        )
    summary = {
        "generated_at": "2026-12-08T00:00:00",
        "config": {
            "llm_mode": "real",
            "llm_model": model,
            "embed_model": "nomic-embed-text",
            "max_rounds": max_rounds,
            "max_subquestions": 3,
            "sources_per_question": 4,
            "search_cache": "on",
        },
        "question_count": len(question_ids),
        "failed_count": 0,
        "scope_mismatch_count": 0,
        "wall_s": float(len(question_ids)),
        "totals": {
            "source_count": 4,
            "fact_count": 6,
            "invalid_citation_count": 0,
            "error_count": 0,
            "total_tokens": total_tokens,
        },
        "results": results,
    }
    (run_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")

    if with_coverage:
        scores = coverage_scores or {"q1": 1.5, "q2": 2.0}
        coverage = {
            "generated_at": "2026-12-08T00:00:00",
            "coverage_score": sum(scores.values()) / len(scores),
            "coverage_pct": sum(scores.values()) / len(scores) / 2 * 100,
            "points_scored": sum(int(score * 2) for score in scores.values()),
            "points_total": len(scores) * 2,
            "items": [
                {
                    "id": qid,
                    "coverage_score": score,
                    "coverage_pct": score / 2 * 100,
                    "points_scored": int(score * 2),
                    "points_total": 2,
                }
                for qid, score in scores.items()
            ],
        }
        (run_dir / "coverage_summary.json").write_text(
            json.dumps(coverage, ensure_ascii=False), encoding="utf-8"
        )
    return run_dir


def test_compare_reports_builds_run_rows(tmp_path):
    run_a = _write_run(tmp_path, "model-a", model="qwen3:8b", max_rounds=2)
    run_b = _write_run(tmp_path, "model-b", model="llama3:8b", max_rounds=3, token_start=200)

    comparison = compare_reports([str(run_a), str(run_b)])

    assert len(comparison["runs"]) == 2
    assert comparison["runs"][0]["run"] == "model-a"
    assert comparison["runs"][0]["model"] == "qwen3:8b"
    assert comparison["runs"][0]["max_rounds"] == 2
    assert comparison["runs"][1]["model"] == "llama3:8b"
    assert comparison["runs"][1]["max_rounds"] == 3
    assert comparison["runs"][0]["coverage_score"] is None
    assert comparison["per_question"] is None

    markdown = to_markdown(comparison)
    assert "qwen3:8b" in markdown
    assert "llama3:8b" in markdown
    assert "max_rounds" in markdown


def test_compare_reports_per_question_coverage_metric(tmp_path):
    run_a = _write_run(
        tmp_path,
        "a",
        model="qwen3:8b",
        max_rounds=2,
        with_coverage=True,
        coverage_scores={"q1": 1.5, "q2": 2.0},
    )
    run_b = _write_run(
        tmp_path,
        "b",
        model="llama3:8b",
        max_rounds=3,
        with_coverage=True,
        coverage_scores={"q1": 0.5, "q2": 1.0},
    )

    comparison = compare_reports([str(run_a), str(run_b)], per_question=True)

    assert comparison["per_question"]["metric"] == "coverage_score"
    rows = {row["question"]: row for row in comparison["per_question"]["rows"]}
    assert rows["q1"]["a"] == 1.5
    assert rows["q1"]["b"] == 0.5
    assert rows["q2"]["a"] == 2.0
    assert rows["q2"]["b"] == 1.0

    markdown = to_markdown(comparison)
    assert "Soru bazlı `coverage_score`" in markdown
    assert "| soru |" in markdown
    assert "| q1" in markdown
    assert "| q2" in markdown


def test_compare_reports_per_question_defaults_to_tokens_without_coverage(tmp_path):
    run_a = _write_run(tmp_path, "a", model="qwen3:8b", max_rounds=2, token_start=100)
    run_b = _write_run(tmp_path, "b", model="llama3:8b", max_rounds=3, token_start=200)

    comparison = compare_reports([str(run_a), str(run_b)], per_question=True)

    assert comparison["per_question"]["metric"] == "total_tokens"
    rows = {row["question"]: row for row in comparison["per_question"]["rows"]}
    assert rows["q1"]["a"] == 100
    assert rows["q1"]["b"] == 200
    assert rows["q2"]["a"] == 101
    assert rows["q2"]["b"] == 201


def test_compare_reports_missing_summary_raises(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()

    with pytest.raises(FileNotFoundError, match="summary.json"):
        compare_reports([str(empty)])
