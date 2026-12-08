import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_run_eval_limit1_mock_writes_reports(tmp_path):
    out_dir = tmp_path / "reports"
    env = {**os.environ, "LLM_MODE": "mock", "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.run(
        [sys.executable, "-m", "eval.run_eval", "--limit", "1", "--reports-dir", str(out_dir)],
        cwd=ROOT,
        env=env,
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=120,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr

    summary = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary["question_count"] == 1
    assert summary["failed_count"] == 0
    assert summary["by_scope"]["in_scope"]["count"] == 1
    assert summary["config"]["llm_model"]
    assert isinstance(summary["config"]["max_rounds"], int)

    q1 = json.loads((out_dir / "q1.json").read_text(encoding="utf-8"))
    assert q1["id"] == "q1"
    assert q1["run_finished"]["report"]["markdown"]
    assert (out_dir / "q1.md").read_text(encoding="utf-8").strip()
