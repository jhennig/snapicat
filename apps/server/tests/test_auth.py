"""Tests for sign-in and role checks on both endpoints. The keys and tokens are made up."""

import asyncio
import json
import time

import azure.functions as func
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from src.generate_xml import handler as export_handler
from src.preview_query import handler as preview_handler
from src.search_books import handler as search_handler
from src.shared import auth_token_validation as auth

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
HANDLERS = [search_handler, export_handler, preview_handler]


@pytest.fixture(autouse=True)
def auth_settings(monkeypatch):
    monkeypatch.setenv("AZURE_TENANT_ID", "tenant")
    monkeypatch.setenv("AZURE_CLIENT_ID", "api")
    monkeypatch.delenv("ALLOWED_ROLES", raising=False)
    monkeypatch.setattr(auth, "get_rsa_public_key", lambda token: KEY.public_key())


def call(handler, monkeypatch, signing_key=KEY, **changes):
    """Call an endpoint. A 400 means access was allowed, because the body is invalid."""

    def fail(*args, **kwargs):
        pytest.fail("OCLC should not be used")

    if hasattr(handler, "get_token_manager"):
        monkeypatch.setattr(handler, "get_token_manager", fail)
    now = int(time.time())
    claims = {
        "aud": "api",
        "iss": "https://login.microsoftonline.com/tenant/v2.0",
        "nbf": now - 10,
        "exp": now + 60,
        "roles": ["BPLOCLC.User"],
        **changes,
    }
    token = jwt.encode(claims, signing_key, algorithm="RS256")
    request = func.HttpRequest(
        "POST", "/", headers={"Authorization": f"Bearer {token}"}, body=json.dumps({"books": "invalid"}).encode()
    )
    return asyncio.run(handler.main(request)).status_code


@pytest.mark.parametrize("handler", HANDLERS)
@pytest.mark.parametrize("role", ["BPLOCLC.User", "BPLOCLC.Admin"])
def test_allows_default_roles(handler, role, monkeypatch):
    assert call(handler, monkeypatch, roles=[role]) == 400


@pytest.mark.parametrize("handler", HANDLERS)
@pytest.mark.parametrize("roles", [[], None, ["Other"], "BPLOCLC.User"])
def test_rejects_users_without_allowed_role(handler, roles, monkeypatch):
    assert call(handler, monkeypatch, roles=roles) == 403


@pytest.mark.parametrize("handler", HANDLERS)
def test_uses_custom_roles(handler, monkeypatch):
    monkeypatch.setenv("ALLOWED_ROLES", "Cataloger, Manager")
    assert call(handler, monkeypatch, roles=["Manager"]) == 400
    assert call(handler, monkeypatch, roles=["BPLOCLC.User"]) == 403


@pytest.mark.parametrize("handler", HANDLERS)
def test_empty_setting_allows_no_one(handler, monkeypatch):
    monkeypatch.setenv("ALLOWED_ROLES", "")
    assert call(handler, monkeypatch) == 403


@pytest.mark.parametrize("handler", HANDLERS)
@pytest.mark.parametrize("changes", [{"aud": "other"}, {"iss": "https://example.com"}, {"exp": 1}])
def test_rejects_invalid_tokens(handler, changes, monkeypatch):
    assert call(handler, monkeypatch, **changes) == 401


@pytest.mark.parametrize("handler", HANDLERS)
def test_rejects_token_signed_with_another_key(handler, monkeypatch):
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    assert call(handler, monkeypatch, signing_key=other_key) == 401


@pytest.mark.parametrize("handler", HANDLERS)
def test_rejects_missing_token(handler):
    request = func.HttpRequest("POST", "/", headers={}, body=b"{}")
    assert asyncio.run(handler.main(request)).status_code == 401


def test_preview_endpoint_returns_the_search_query(monkeypatch):
    monkeypatch.setenv("OCLC_WSKEY", "fake-key")
    monkeypatch.setenv("OCLC_SECRET", "fake-secret")
    now = int(time.time())
    token = jwt.encode(
        {
            "aud": "api",
            "iss": "https://login.microsoftonline.com/tenant/v2.0",
            "nbf": now - 10,
            "exp": now + 60,
            "roles": ["BPLOCLC.User"],
        },
        KEY,
        algorithm="RS256",
    )
    body = {"appendSearchQuery": "ti:{}", "row": {"ti": "Dune: a novel"}}
    request = func.HttpRequest(
        "POST", "/", headers={"Authorization": f"Bearer {token}"}, body=json.dumps(body).encode()
    )
    response = asyncio.run(preview_handler.main(request))

    assert response.status_code == 200
    assert json.loads(response.get_body()) == {"success": True, "query": "ti:Dune a novel", "error": ""}
