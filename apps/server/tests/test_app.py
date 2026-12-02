"""Tests for serving the client pages and unknown routes."""

import importlib
import json

import pytest

from tests.asgi import call


@pytest.fixture
def load_app(monkeypatch, tmp_path):
    def load(with_pages=True):
        monkeypatch.setenv("DEV_USER", "tester")
        monkeypatch.delenv("AUTH_PROXY_SECRET", raising=False)
        if with_pages:
            (tmp_path / "index.html").write_text("<title>snAPIcat test page</title>")
            (tmp_path / "assets").mkdir()
            (tmp_path / "assets" / "app.js").write_text("console.log('ok')")
        monkeypatch.setenv("CLIENT_DIST", str(tmp_path))
        import app

        return importlib.reload(app).app

    yield load
    monkeypatch.undo()
    import app

    importlib.reload(app)


def test_serves_client_pages(load_app):
    app = load_app()
    assert call(app, "GET", "/") == (200, b"<title>snAPIcat test page</title>")
    assert call(app, "GET", "/assets/app.js") == (200, b"console.log('ok')")


def test_does_not_serve_files_outside_the_pages(load_app):
    app = load_app()
    assert call(app, "GET", "/../app.py")[0] == 404


def test_api_routes_are_not_replaced_by_pages(load_app):
    app = load_app()
    code, body = call(app, "GET", "/api/me")
    assert code == 200 and json.loads(body)["user"] == "tester"
    assert call(app, "GET", "/api/unknown")[0] == 404


def test_explains_missing_pages(load_app):
    app = load_app(with_pages=False)
    code, body = call(app, "GET", "/")
    assert code == 503
    assert "npm run build" in json.loads(body)["error"]


def test_health_shows_settings_without_values(load_app, monkeypatch):
    monkeypatch.setenv("OCLC_WSKEY", "real-looking-key")
    monkeypatch.setenv("OCLC_SECRET", "real-looking-secret")
    code, body = call(load_app(), "GET", "/health")
    assert code == 200
    assert b"real-looking" not in body
    assert json.loads(body)["sign_in"] == "local testing"
