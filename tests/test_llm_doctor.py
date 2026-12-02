import os

import httpx
import pytest

from llm import doctor


def _server(*, models=("qwen3:8b", "nomic-embed-text:latest"), chat_status=200, down=False):
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if down:
            raise httpx.ConnectError("bağlantı reddedildi", request=request)
        match request.url.path:
            case "/api/version":
                return httpx.Response(200, json={"version": "0.9.0"})
            case "/api/tags":
                return httpx.Response(200, json={"models": [{"name": m} for m in models]})
            case "/api/chat":
                return httpx.Response(chat_status, json={"message": {"content": "OK"}, "eval_count": 2})
            case "/api/embed":
                return httpx.Response(200, json={"embeddings": [[0.1, 0.2, 0.3]]})
        return httpx.Response(404)

    http = httpx.Client(base_url="http://test", transport=httpx.MockTransport(handler))
    return http, calls


def _run(http, **kw):
    return doctor.run_checks(http, "qwen3:8b", "nomic-embed-text", **kw)


def test_all_checks_pass():
    http, calls = _server()
    checks = _run(http)
    assert all(c.ok for c in checks), checks
    assert [c.name for c in checks][-2:] == ["Sohbet denemesi", "Embedding denemesi"]
    assert "3 boyutlu" in checks[-1].detail
    assert calls == ["/api/version", "/api/tags", "/api/chat", "/api/embed"]


def test_unreachable_server_stops_early():
    http, calls = _server(down=True)
    checks = _run(http)
    assert len(checks) == 1 and not checks[0].ok
    assert calls == ["/api/version"]


def test_missing_model_reports_pull_command_and_skips_calls():
    http, calls = _server(models=("nomic-embed-text:latest",))
    checks = _run(http)
    missing = next(c for c in checks if c.name == "Model: qwen3:8b")
    assert not missing.ok and "ollama pull qwen3:8b" in missing.detail
    assert "/api/chat" not in calls


def test_quick_mode_makes_no_model_calls():
    http, calls = _server()
    assert all(c.ok for c in _run(http, quick=True))
    assert calls == ["/api/version", "/api/tags"]


def test_chat_error_is_reported():
    http, _ = _server(chat_status=500)
    chat = next(c for c in _run(http) if c.name == "Sohbet denemesi")
    assert not chat.ok and "HTTP 500" in chat.detail


@pytest.mark.parametrize(
    "installed,wanted,expected",
    [
        (["qwen3:8b"], "qwen3:8b", True),
        (["nomic-embed-text:latest"], "nomic-embed-text", True),
        (["qwen3:14b"], "qwen3:8b", False),
    ],
)
def test_model_name_matching(installed, wanted, expected):
    assert doctor._has_model(installed, wanted) is expected


def test_main_exit_code(monkeypatch, capsys):
    http, _ = _server(down=True)
    monkeypatch.setattr(doctor.httpx, "Client", lambda **kw: http)
    assert doctor.main(["--host", "http://test"]) == 1
    assert "ulaşılamadı" in capsys.readouterr().out


@pytest.mark.skipif(not os.getenv("RUN_OLLAMA_TESTS"), reason="RUN_OLLAMA_TESTS=1 ile çalışır")
def test_real_server():
    assert doctor.main([]) == 0
