"""Local-only Browser Use 1.0.12 + Ollama smoke test.

This is deliberately NOT wired into the job application adapter. Browser Use 1.x
runs model-authored Python in a persistent REPL, so this script only visits the
fixed public example.com page. Never use it with candidate data, logged-in
profiles, job application forms, or production workflows.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import urllib.error
import urllib.request
from urllib.parse import urlsplit

DEFAULT_MODEL = "qwen2.5:7b"
DEFAULT_BASE_URL = "http://127.0.0.1:11434/v1"


def validate_local_base_url(value: str) -> str:
    """Accept only Ollama's loopback HTTP endpoint; never send prompts remotely."""
    parsed = urlsplit((value or "").strip())
    host = (parsed.hostname or "").lower()
    if (
        parsed.scheme != "http"
        or host not in {"127.0.0.1", "localhost", "::1"}
        or parsed.username
        or parsed.password
        or parsed.port not in (None, 11434)
        or parsed.path not in ("", "/", "/v1")
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Ollama URL must be a local loopback endpoint on port 11434.")
    return f"http://[{host}]:11434" if ":" in host else f"http://{host}:11434"


def check_ollama_model(base_url: str, model: str) -> None:
    origin = validate_local_base_url(base_url)
    request = urllib.request.Request(origin + "/api/tags", headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, urllib.error.URLError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            "Ollama is not responding locally. Start Ollama and run ollama list."
        ) from exc

    available = {
        str(item.get("name", "")).strip()
        for item in payload.get("models", [])
        if isinstance(item, dict)
    }
    if model not in available:
        raise RuntimeError(
            f"Model '{model}' is not installed. Run ollama pull {model} first. "
            f"Installed models: {', '.join(sorted(available)) or '(none)'}"
        )


async def run_smoke_test(model: str, base_url: str) -> str:
    # Lazy import keeps validation tests independent from the isolated 1.x package.
    from browser_use import Agent, Browser, ChatOpenAI

    llm = ChatOpenAI(
        model=model,
        base_url=base_url.rstrip("/"),
        api_key="ollama",
        temperature=0,
    )
    browser = Browser("chromium")
    agent = Agent(
        task=(
            "Open https://example.com. Read the page title and main heading. "
            "Return both as plain text. Do not follow links, navigate elsewhere, "
            "interact with forms, enter data, or submit anything."
        ),
        llm=llm,
        browser=browser,
    )
    try:
        result = await agent.run(max_steps=5)
        return str(result.final_result() or "")
    finally:
        close = getattr(browser, "close", None)
        if callable(close):
            maybe_awaitable = close()
            if hasattr(maybe_awaitable, "__await__"):
                await maybe_awaitable


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a local Browser Use + Ollama smoke test.")
    parser.add_argument("--model", default=os.getenv("BROWSER_USE_LOCAL_MODEL", DEFAULT_MODEL))
    parser.add_argument("--base-url", default=os.getenv("OLLAMA_BASE_URL", DEFAULT_BASE_URL))
    args = parser.parse_args()

    try:
        validate_local_base_url(args.base_url)
        check_ollama_model(args.base_url, args.model)
        output = asyncio.run(run_smoke_test(args.model, args.base_url))
    except Exception as exc:
        print(f"Local Browser Use check failed: {type(exc).__name__}: {exc}")
        return 1

    print("Local Browser Use smoke test finished.")
    print(output or "(The agent returned no text.)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
