import json
import sys
from types import SimpleNamespace

import browser_apply
import main


def test_storage_state_uses_render_bootstrap_when_encrypted_store_fails(monkeypatch):
    state = {"cookies": [{"name": "hhuid", "value": "synthetic"}], "origins": []}

    def broken_store(_provider):
        raise RuntimeError("synthetic encrypted-store failure")

    monkeypatch.setattr("browser_session_store.load_browser_session", broken_store)
    monkeypatch.setenv("HH_STORAGE_STATE_JSON", json.dumps(state))

    assert browser_apply._storage_state() == state


def test_hh_search_uses_authenticated_web_fallback_after_api_is_disabled(monkeypatch):
    expected = [{"source": "hh", "url": "https://hh.ru/vacancy/123", "title": "Junior React"}]
    calls = []

    def web_search(category, query, remote_only=True, area=None):
        calls.append((category, query, remote_only, area))
        return expected

    monkeypatch.setattr(main, "_HH_API_DISABLED", True)
    monkeypatch.setattr(main, "hh_rss_search", lambda *args, **kwargs: [])
    monkeypatch.setitem(sys.modules, "hh_web_search", SimpleNamespace(search_hh_web=web_search))

    result = main.hh_search("frontend", "junior React")

    assert result == expected
    assert calls == [("frontend", "junior React", True, None)]


def test_hh_search_falls_back_to_rss_if_saved_session_is_unavailable(monkeypatch):
    rss = [{"source": "hh", "url": "https://hh.ru/vacancy/456", "title": "Junior HTML"}]

    def web_search(*args, **kwargs):
        raise RuntimeError("synthetic missing session")

    monkeypatch.setattr(main, "_HH_API_DISABLED", True)
    monkeypatch.setattr(main, "hh_rss_search", lambda *args, **kwargs: rss)
    monkeypatch.setitem(sys.modules, "hh_web_search", SimpleNamespace(search_hh_web=web_search))

    assert main.hh_search("layout", "junior HTML") == rss
