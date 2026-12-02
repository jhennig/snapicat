"""Tests for sign-in through the web server, and for blocking forged requests."""

import json

import pytest

from src.shared import auth
from tests.asgi import call

SECRET = "made-up-secret"
SIGNED_IN = {"X-Proxy-Secret": SECRET, "X-Remote-User": "cataloger1", "X-Snapicat-Request": "1"}
ENDPOINTS = ["/api/search_books", "/api/generate_xml", "/api/preview_query"]


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    for name in ("DEV_USER", "ALLOWED_USERS", "ALLOWED_GROUPS", "AUTH_USER_HEADER", "AUTH_GROUPS_HEADER", "DEMO_MODE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AUTH_PROXY_SECRET", SECRET)
    monkeypatch.setenv("ALLOWED_USERS", "cataloger1, Cataloger2")


@pytest.fixture
def app():
    from app import app

    return app


def status(app, headers, path="/api/preview_query", method="POST"):
    body = {"appendSearchQuery": "", "row": {"ti": "Dune"}} if method == "POST" else None
    return call(app, method, path, headers, body)[0]


@pytest.mark.parametrize("path", ENDPOINTS + ["/api/me"])
def test_requires_the_web_server_secret(app, path):
    method = "GET" if path == "/api/me" else "POST"
    assert status(app, {**SIGNED_IN, "X-Proxy-Secret": "wrong"}, path, method) == 403
    assert status(app, {k: v for k, v in SIGNED_IN.items() if k != "X-Proxy-Secret"}, path, method) == 403


def test_allows_listed_users_and_ignores_case(app):
    assert status(app, SIGNED_IN) == 200
    assert status(app, {**SIGNED_IN, "X-Remote-User": "CATALOGER2"}) == 200


@pytest.mark.parametrize("user", ["", "(null)", "someone-else"])
def test_rejects_missing_or_unlisted_users(app, user):
    assert status(app, {**SIGNED_IN, "X-Remote-User": user}) in (401, 403)


def test_unlisted_user_sees_their_username(app):
    code, body = call(app, "GET", "/api/me", {**SIGNED_IN, "X-Remote-User": "someone-else"})
    assert code == 403
    assert "signed in as someone-else" in json.loads(body)["error"]


def test_allows_groups(app, monkeypatch):
    monkeypatch.setenv("ALLOWED_USERS", "")
    monkeypatch.setenv("ALLOWED_GROUPS", "library-catalogers")
    headers = {**SIGNED_IN, "X-Remote-User": "anyone"}
    assert status(app, {**headers, "X-Remote-Groups": "staff;library-catalogers"}) == 200
    assert status(app, {**headers, "X-Remote-Groups": "staff"}) == 403


def test_star_allows_any_signed_in_user(app, monkeypatch):
    monkeypatch.setenv("ALLOWED_USERS", "*")
    assert status(app, {**SIGNED_IN, "X-Remote-User": "anyone"}) == 200
    assert status(app, {**SIGNED_IN, "X-Remote-User": ""}) == 401


def test_no_allowed_users_means_no_one(app, monkeypatch):
    monkeypatch.setenv("ALLOWED_USERS", "")
    assert status(app, SIGNED_IN) == 403


def test_custom_user_header(app, monkeypatch):
    monkeypatch.setenv("AUTH_USER_HEADER", "X-Eppn")
    headers = {k: v for k, v in SIGNED_IN.items() if k != "X-Remote-User"}
    assert status(app, {**headers, "X-Eppn": "cataloger1"}) == 200
    assert status(app, SIGNED_IN) == 401


def test_without_secret_setting_no_one_is_allowed(app, monkeypatch):
    monkeypatch.delenv("AUTH_PROXY_SECRET")
    assert status(app, {**SIGNED_IN, "X-Proxy-Secret": ""}) == 503


@pytest.mark.parametrize("path", ENDPOINTS)
def test_blocks_requests_without_the_app_header(app, path):
    headers = {k: v for k, v in SIGNED_IN.items() if k != "X-Snapicat-Request"}
    code, body = call(app, "POST", path, headers, {"books": []})
    assert code == 403
    assert "didn't come from the snAPIcat pages" in json.loads(body)["error"]


def test_me_returns_the_user(app):
    code, body = call(app, "GET", "/api/me", SIGNED_IN)
    assert code == 200
    assert json.loads(body) == {"user": "cataloger1", "demo": False, "localTesting": False}


def test_local_testing_user(app, monkeypatch):
    monkeypatch.delenv("AUTH_PROXY_SECRET")
    monkeypatch.setenv("DEV_USER", "tester")
    monkeypatch.setenv("ALLOWED_USERS", "")
    code, body = call(app, "GET", "/api/me", {})
    assert json.loads(body) == {"user": "tester", "demo": False, "localTesting": True}


def test_refuses_local_testing_user_on_a_server(monkeypatch):
    monkeypatch.setenv("DEV_USER", "tester")
    with pytest.raises(RuntimeError, match="DEV_USER"):
        auth.check_settings()
