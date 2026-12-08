import json

import pytest

from eval.score_coverage import build_template, summarize_scores, write_template


def test_build_template_creates_null_scores():
    questions = [
        {
            "id": "q1",
            "type": "comparison",
            "question": "Soru?",
            "in_scope": True,
            "expected_points": ["Birinci nokta.", "İkinci nokta."],
        }
    ]

    payload = build_template(questions)

    assert payload["version"] == 1
    item = payload["items"][0]
    assert item["id"] == "q1"
    assert item["report"] == "q1.md"
    assert [point["score"] for point in item["expected_points"]] == [None, None]
    assert item["expected_points"][0]["point"] == "Birinci nokta."


def test_write_template_writes_json(tmp_path):
    questions = [
        {
            "id": "q2",
            "type": "explanation",
            "question": "Başka soru?",
            "in_scope": False,
            "expected_points": ["Tek nokta."],
        }
    ]
    out_path = tmp_path / "coverage_scores.json"

    write_template(out_path, questions)

    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["items"][0]["id"] == "q2"
    assert payload["items"][0]["in_scope"] is False


def test_summarize_scores_computes_coverage():
    payload = {
        "items": [
            {
                "id": "q1",
                "type": "comparison",
                "in_scope": True,
                "question": "Soru 1",
                "expected_points": [
                    {"index": 0, "point": "a", "score": 2},
                    {"index": 1, "point": "b", "score": 1},
                    {"index": 2, "point": "c", "score": 0},
                ],
            },
            {
                "id": "q2",
                "type": "out_of_scope",
                "in_scope": False,
                "question": "Soru 2",
                "expected_points": [
                    {"index": 0, "point": "x", "score": 2},
                    {"index": 1, "point": "y", "score": 2},
                ],
            },
            {
                "id": "q3",
                "type": "explanation",
                "in_scope": None,
                "question": "Soru 3",
                "expected_points": [{"index": 0, "point": "z"}],
            },
        ]
    }

    summary = summarize_scores(payload)

    q1, q2, q3 = summary["items"]
    assert q1["coverage_score"] == 1.0
    assert q1["coverage_pct"] == 50.0
    assert q1["points_scored"] == 3
    assert q2["coverage_score"] == 2.0
    assert q2["coverage_pct"] == 100.0
    assert q3["coverage_score"] == 0.0
    assert q3["points_unscored"] == 1

    assert summary["question_count"] == 3
    assert summary["coverage_score"] == 1.0
    assert summary["coverage_pct"] == 50.0
    assert summary["points_total"] == 6
    assert summary["points_scored"] == 5
    assert summary["points_unscored"] == 1
    assert summary["items_with_unscored_points"] == 1

    assert summary["by_scope"]["in_scope"]["count"] == 1
    assert summary["by_scope"]["out_of_scope"]["coverage_score"] == 2.0
    assert summary["by_scope"]["unknown"]["count"] == 1


def test_summarize_scores_rejects_invalid_score():
    payload = {
        "items": [
            {
                "id": "bad",
                "expected_points": [{"index": 0, "point": "x", "score": 3}],
            }
        ]
    }

    with pytest.raises(ValueError, match="score 0, 1, 2 veya null olmalı"):
        summarize_scores(payload)
