"""Shared fixtures. Tests use made-up data and must never contact OCLC."""

import pytest
import requests

from src.shared.oclc_service import OCLCService


class FakeTokenManager:
    def get_shared_token(self):
        return "fake-token"


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    def blocked(*args, **kwargs):
        # pytest.fail is not an Exception subclass, so the service's broad
        # "except Exception" blocks cannot hide it.
        pytest.fail("Test tried to make a real network request")

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", blocked)


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setenv("OCLC_WSKEY", "fake-key")
    monkeypatch.setenv("OCLC_SECRET", "fake-secret")
    return OCLCService(FakeTokenManager())


@pytest.fixture
def make_response():
    def make(body, status=200, content_type="application/json", remaining="100"):
        response = requests.Response()
        response.status_code = status
        response._content = body if isinstance(body, bytes) else body.encode("utf-8")
        response.headers["Content-Type"] = content_type
        response.headers["x-ratelimit-remaining-day"] = remaining
        return response

    return make
