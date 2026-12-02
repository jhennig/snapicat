"""Tests for OCLC token reuse, standalone server defaults and error responses. All data is made up."""

import asyncio
import importlib
import json
import textwrap

import azure.functions as func
import pytest
import requests

from src.search_books import handler as search_handler
from src.shared import oclc_token_manager


class Response:
    def __init__(self, token):
        self.token = token

    def raise_for_status(self):
        pass

    def json(self):
        return {"access_token": self.token, "expires_in": 3600}


@pytest.fixture
def token_requests(monkeypatch):
    monkeypatch.setenv("OCLC_WSKEY", "fake-key")
    monkeypatch.setenv("OCLC_SECRET", "fake-secret")
    monkeypatch.setattr(oclc_token_manager, "_shared_manager", None)
    calls = []

    def post(url, **kwargs):
        calls.append(kwargs)
        return Response(f"token-{len(calls)}")

    monkeypatch.setattr(oclc_token_manager.requests, "post", post)
    return calls


def test_token_is_shared_and_reused(token_requests):
    first = oclc_token_manager.get_token_manager()
    second = oclc_token_manager.get_token_manager()

    assert first is second
    assert first.get_shared_token() == "token-1"
    assert second.get_shared_token() == "token-1"
    assert len(token_requests) == 1
    assert token_requests[0]["timeout"] == 30


def test_rejected_token_is_replaced_on_retry(token_requests, monkeypatch, make_response):
    from src.shared.oclc_service import OCLCService

    service = OCLCService(oclc_token_manager.get_token_manager())
    service._retry_delay = 0
    sent_tokens = []

    def send(session, request, **kwargs):
        sent_tokens.append(request.headers["Authorization"])
        status = 401 if len(sent_tokens) == 1 else 200
        return make_response('{"numberOfRecords": 0}', status=status)

    monkeypatch.setattr(requests.Session, "send", send)
    asyncio.run(service.batch_search([{"rowId": 1, "ti": "Dune"}], "", "bestMatch", False))

    assert sent_tokens == ["Bearer token-1", "Bearer token-2"]


@pytest.fixture
def standalone_app(monkeypatch):
    def load(**settings):
        for name in ("CORS_ORIGINS", "HOST", "AUTO_RELOAD"):
            monkeypatch.delenv(name, raising=False)
        for name, value in settings.items():
            monkeypatch.setenv(name, value)
        import app

        return importlib.reload(app)

    return load


def cors_options(module):
    (middleware,) = [m for m in module.app.user_middleware if m.cls.__name__ == "CORSMiddleware"]
    return middleware.kwargs


def test_standalone_cors_allows_only_local_client_by_default(standalone_app):
    options = cors_options(standalone_app())
    assert options["allow_origins"] == ["http://localhost:5174"]
    assert options["allow_credentials"] is False


def test_standalone_cors_uses_configured_sites_without_credentials(standalone_app):
    options = cors_options(standalone_app(CORS_ORIGINS="https://a.example, https://b.example"))
    assert options["allow_origins"] == ["https://a.example", "https://b.example"]
    assert options["allow_credentials"] is False


def test_standalone_server_starts_locally_without_reload(standalone_app, monkeypatch):
    module = standalone_app()
    started = {}
    monkeypatch.setattr("uvicorn.run", lambda *args, **kwargs: started.update(kwargs))
    source = open(module.__file__).read().split('if __name__ == "__main__":', 1)[1]
    exec(textwrap.dedent(source), vars(module))

    assert started["host"] == "127.0.0.1"
    assert started["reload"] is False


def test_unexpected_error_hides_details(monkeypatch):
    async def allow(req):
        return {"roles": ["BPLOCLC.User"]}

    def broken():
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(search_handler, "validate_token", allow)
    monkeypatch.setattr(search_handler, "get_token_manager", broken)
    body = json.dumps({"books": [{"ti": "Dune"}]}).encode()
    response = asyncio.run(search_handler.main(func.HttpRequest("POST", "/", body=body)))

    assert response.status_code == 500
    assert "secret internal detail" not in response.get_body().decode()
    assert "Reference:" in response.get_body().decode()
