"""Tests for demo mode, which uses made-up OCLC records."""

import asyncio
import base64
import json
import xml.etree.ElementTree as ET

import pytest
import requests

from src.shared import demo_oclc
from tests.asgi import call

HEADERS = {"X-Snapicat-Request": "1"}


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("DEV_USER", "demo")
    for name in ("AUTH_PROXY_SECRET", "OCLC_WSKEY", "OCLC_SECRET", "ALLOWED_USERS", "ALLOWED_GROUPS"):
        monkeypatch.delenv(name, raising=False)
    from app import app

    return app


def search(app, rows, custom_query=""):
    body = {"books": rows, "appendSearchQuery": custom_query, "sortingOrder": "bestMatch"}
    code, content = call(app, "POST", "/api/search_books", HEADERS, body)
    assert code == 200
    return json.loads(content)


def test_demo_search_needs_no_oclc_key_and_is_repeatable(app):
    rows = [{"rowId": i, "ti": f"Title {i}", "au": "Author"} for i in range(30)]
    first = search(app, rows)
    assert first == search(app, rows)

    found = [b for b in first["books"] if b["oclc_number"]]
    not_found = [b for b in first["books"] if not b["oclc_number"]]
    assert found and not_found
    assert all(b["ti_new"].endswith("(demo record)") for b in found)
    assert all(b["error"] for b in not_found)


@pytest.mark.parametrize("export_format", ["marcxml", "marc"])
def test_demo_export_reports_missing_records(app, export_format):
    numbers = ["10000001", "10000007", "10000002"]
    code, content = call(app, "POST", "/api/generate_xml", HEADERS, {"books": numbers, "format": export_format})
    data = json.loads(content)

    assert code == 200
    assert data["missing"] == ["10000007"]
    file = base64.b64decode(data["content_base64"])
    if export_format == "marcxml":
        assert len(ET.fromstring(file)) == 2
    else:
        assert file.count(b"\x1d") == 2


def test_demo_marc_records_are_valid():
    record = demo_oclc.marc_record("10000001", "Café: a demo")
    assert int(record[:5]) == len(record)
    base = int(record[12:17])
    assert record[base - 1:base] == b"\x1e"
    assert record.endswith(b"\x1d")
    assert "Café: a demo".encode() in record


def test_demo_never_contacts_oclc(app, monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("Demo mode contacted the network")

    monkeypatch.setattr(requests.Session, "send", fail)
    monkeypatch.setattr(requests, "get", fail)
    monkeypatch.setattr(requests, "post", fail)
    search(app, [{"rowId": 1, "ti": "Dune"}])
    call(app, "POST", "/api/generate_xml", HEADERS, {"books": ["10000001"], "format": "marc"})


def test_me_reports_demo_mode(app):
    code, content = call(app, "GET", "/api/me")
    assert json.loads(content) == {"user": "demo", "demo": True, "localTesting": True}
