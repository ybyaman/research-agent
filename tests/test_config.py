import pytest

from config import _ollama_host


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("http://localhost:11434", "http://localhost:11434"),
        ("http://100.82.25.1:11434/", "http://100.82.25.1:11434"),
        ("0.0.0.0:11434", "http://localhost:11434"),
        ("0.0.0.0", "http://localhost"),
        ("http://0.0.0.0:11434", "http://localhost:11434"),
        ("myserver:11434", "http://myserver:11434"),
        ("https://ollama.example.org", "https://ollama.example.org"),
    ],
)
def test_ollama_host_is_normalized_for_client(value, expected):
    assert _ollama_host(value) == expected
