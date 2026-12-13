import json

from graph.history import load_run


def _write(path, records):
    path.write_text("\n".join(r if isinstance(r, str) else json.dumps(r) for r in records) + "\n", encoding="utf-8")


def test_load_run_collects_question_sources_and_report(tmp_path):
    log = tmp_path / "run.jsonl"
    source = {"url": "https://a.example/x", "title": "A", "kind": "web"}
    _write(log, [
        {"node": "scope", "question": "  RAG   nedir? ", "seconds": 1, "output": {"scope": {}}},
        {"node": "searcher", "seconds": 1, "output": {"sources": [source, {"url": "https://b.example", "title": "B"}]}},
        {"node": "searcher", "seconds": 1, "output": {"sources": [source]}},
        {"node": "writer", "seconds": 1, "output": {"report": {"title": "t", "markdown": "# Rapor\n\nmetin [1]"}}},
    ])

    run = load_run(log)

    assert run.question == "RAG nedir?"
    assert [s["url"] for s in run.sources] == ["https://a.example/x", "https://b.example"]
    assert run.sources[1]["kind"] == ""
    assert run.report_markdown == "# Rapor\n\nmetin [1]"
    assert run.skipped == 0


def test_load_run_without_writer_has_no_report(tmp_path):
    log = tmp_path / "partial.jsonl"
    _write(log, [
        {"node": "scope", "question": "Soru", "seconds": 1, "output": {}},
        {"node": "searcher", "seconds": 1, "output": {"sources": [{"url": "https://a.example", "title": "A"}]}},
    ])

    run = load_run(log)

    assert run.report_markdown is None
    assert len(run.sources) == 1


def test_load_run_skips_broken_lines_and_bad_sources(tmp_path):
    log = tmp_path / "broken.jsonl"
    _write(log, [
        "{bozuk",
        {"node": "searcher", "output": "metin"},
        {"node": "searcher", "seconds": 1, "output": {"sources": ["x", {"url": 5, "title": "A"}, {"title": "eksik"}]}},
        {"node": "writer", "seconds": 1, "output": {"report": {"markdown": "   "}}},
    ])

    run = load_run(log)

    assert run.skipped == 2
    assert run.sources == []
    assert run.report_markdown is None
