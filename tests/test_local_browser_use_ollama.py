from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

MODULE_PATH = Path(__file__).parents[1] / "scripts" / "local_browser_use_ollama.py"
SPEC = importlib.util.spec_from_file_location("local_browser_use_ollama", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:11434/v1",
        "http://localhost:11434/v1",
        "http://[::1]:11434/v1",
    ],
)
def test_accepts_loopback_ollama_urls(url):
    assert MODULE.validate_local_base_url(url).startswith("http://")


@pytest.mark.parametrize(
    "url",
    [
        "https://api.openai.com/v1",
        "http://192.168.1.10:11434/v1",
        "http://example.com:11434/v1",
        "http://localhost:8080/v1",
        "http://user:pass@localhost:11434/v1",
    ],
)
def test_rejects_non_local_or_unexpected_endpoints(url):
    with pytest.raises(ValueError):
        MODULE.validate_local_base_url(url)


def test_checks_model_against_local_ollama_tags(monkeypatch):
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return b'{"models":[{"name":"qwen2.5:7b"}]}'

    monkeypatch.setattr(MODULE.urllib.request, "urlopen", lambda *_a, **_k: Response())
    MODULE.check_ollama_model("http://127.0.0.1:11434/v1", "qwen2.5:7b")


def test_missing_model_has_actionable_error(monkeypatch):
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return b'{"models":[]}'

    monkeypatch.setattr(MODULE.urllib.request, "urlopen", lambda *_a, **_k: Response())
    with pytest.raises(RuntimeError, match="ollama pull"):
        MODULE.check_ollama_model("http://127.0.0.1:11434/v1", "qwen2.5:7b")
