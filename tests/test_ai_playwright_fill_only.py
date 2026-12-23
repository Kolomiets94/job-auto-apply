import json

import pytest

from ai_field_mapper import AIFieldMappingError, map_form_fields
from ai_playwright_fill_only import request_is_allowed


def test_workers_ai_receives_only_field_metadata_and_returns_whitelisted_mapping(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "test-token")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "test-account")
    captured = {}

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": '{"mappings":[{"index":0,"value_key":"email"}]}'}}]}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured["payload"] = kwargs["json"]
        return Response()

    monkeypatch.setattr("ai_field_mapper.requests.post", fake_post)
    mapping = map_form_fields([{"label": "Email address", "type": "email", "required": True}])
    assert mapping == {0: "email"}
    assert "private@example.com" not in json.dumps(captured["payload"])
    assert captured["payload"]["model"] == "@cf/zai-org/glm-4.7-flash"


def test_ai_mapping_rejects_unapproved_value_key(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "test-token")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "test-account")

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": '{"mappings":[{"index":0,"value_key":"arbitrary_text"}]}'}}]}

    monkeypatch.setattr("ai_field_mapper.requests.post", lambda *a, **k: Response())
    with pytest.raises(AIFieldMappingError):
        map_form_fields([{"label": "Anything", "type": "text"}])


def test_network_policy_allows_only_initial_document_and_same_origin_static_gets():
    origin = "https://jobs.example.org/apply"
    assert request_is_allowed(
        method="GET", resource_type="document", request_url=origin,
        origin=origin, is_navigation=True, is_initial_navigation=True,
    )
    assert request_is_allowed(
        method="GET", resource_type="script", request_url="https://jobs.example.org/app.js",
        origin=origin, is_navigation=False,
    )
    assert not request_is_allowed(
        method="GET", resource_type="image", request_url="https://jobs.example.org/tracker",
        origin=origin, is_navigation=False, allow_static_resources=False,
    )
    assert not request_is_allowed(
        method="POST", resource_type="document", request_url=origin,
        origin=origin, is_navigation=True,
    )
    assert not request_is_allowed(
        method="GET", resource_type="xhr", request_url="https://jobs.example.org/api/submit",
        origin=origin, is_navigation=False,
    )
    assert not request_is_allowed(
        method="GET", resource_type="script", request_url="https://cdn.example.net/app.js",
        origin=origin, is_navigation=False,
    )
    assert not request_is_allowed(
        method="GET", resource_type="document", request_url="https://jobs.example.org/success",
        origin=origin, is_navigation=True,
    )
