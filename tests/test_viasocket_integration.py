import jwt
import pytest

from viasocket_http import APP_CONFIG, embed_token, is_configured
from viasocket_automations import ACTION_DEFINITIONS, ViaSocketFlowError, _flow_key


def test_viasocket_integration_actions_match_documented_catalog():
    assert APP_CONFIG["gmail"]["actions"]["Search_Email_Messages"] == {
        "version": "v23", "action_id": "rowr1h03w5cx"
    }
    assert APP_CONFIG["gmail"]["actions"]["Send_Email"] == {
        "version": "v57", "action_id": "rowogelpy0h6"
    }
    assert APP_CONFIG["telegram"]["actions"]["Send_Message"] == {
        "version": "v33", "action_id": "rowg5vf64"
    }
    assert ("gmail", "Search_Email_Messages") in ACTION_DEFINITIONS
    assert ("gmail", "Send_Email") in ACTION_DEFINITIONS
    assert ("telegram", "Send_Message") in ACTION_DEFINITIONS


def test_viasocket_is_disabled_without_product_keys(monkeypatch):
    for key in ("VIASOCKET_ORG_ID", "VIASOCKET_PROJECT_ID", "VIASOCKET_EMBED_SECRET"):
        monkeypatch.delenv(key, raising=False)
    assert is_configured() is False


def test_embed_token_is_scoped_to_stable_product_user(monkeypatch):
    monkeypatch.setenv("VIASOCKET_ORG_ID", "org-test")
    monkeypatch.setenv("VIASOCKET_PROJECT_ID", "project-test")
    monkeypatch.setenv("VIASOCKET_EMBED_SECRET", "test-signing-secret-not-for-production")
    token = embed_token("job-auto-apply-owner", 3600)
    claims = jwt.decode(token, "test-signing-secret-not-for-production", algorithms=["HS256"])
    assert claims["org_id"] == "org-test"
    assert claims["project_id"] == "project-test"
    assert claims["unique_identifier"] == "job-auto-apply-owner"
    assert "exp" in claims


def test_flow_key_must_be_configured_and_long_enough(monkeypatch):
    monkeypatch.delenv("VIASOCKET_FLOW_KEY", raising=False)
    with pytest.raises(ViaSocketFlowError):
        _flow_key()
    monkeypatch.setenv("VIASOCKET_FLOW_KEY", "short")
    with pytest.raises(ViaSocketFlowError):
        _flow_key()
    monkeypatch.setenv("VIASOCKET_FLOW_KEY", "a" * 64)
    assert _flow_key() == "a" * 64
