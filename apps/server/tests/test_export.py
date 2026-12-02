"""Tests for MARC exports. The records are made up."""

import asyncio
import base64
import json
import xml.etree.ElementTree as ET

import azure.functions as func
import pytest
import requests
from fastapi import Request

from src.generate_xml import handler

NS = "{http://www.loc.gov/MARC21/slim}"
# Contains UTF-8 and a byte that isn't valid UTF-8 (as in MARC-8)
BINARY_RECORD = b"made-up Caf\xc3\xa9 \xe2\x1e\x1d"


def marcxml(title):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<record xmlns="http://www.loc.gov/MARC21/slim"><leader>  a  </leader><title>{title}</title></record>'
    )


def run_export(service, monkeypatch, responses, export_format):
    monkeypatch.setattr(requests, "get", lambda url, **kwargs: responses[url.rsplit("/", 1)[-1]])
    return asyncio.run(service.generate_xml(list(responses), export_format))


def test_marcxml_keeps_order_text_and_spaces(service, monkeypatch, make_response):
    # The response has no charset, so this also checks that we use the XML's own encoding
    content, missing = run_export(
        service,
        monkeypatch,
        {
            "222": make_response(marcxml("Café 東京"), content_type="text/xml"),
            "111": make_response(marcxml("Second"), content_type="text/xml"),
        },
        "marcxml",
    )

    root = ET.fromstring(content)
    assert root.tag == f"{NS}collection"
    assert [el.text for el in root.iter(f"{NS}title")] == ["Café 東京", "Second"]
    assert [el.text for el in root.iter(f"{NS}leader")] == ["  a  ", "  a  "]
    assert missing == []


@pytest.mark.parametrize(
    "xml",
    [
        '<m:record xmlns:m="http://www.loc.gov/MARC21/slim"><m:title>A</m:title></m:record>',
        "<record><title>A</title></record>",
        '<collection xmlns="http://www.loc.gov/MARC21/slim"><record><title>A</title></record></collection>',
    ],
    ids=["prefixed", "no-namespace", "wrapped"],
)
def test_marcxml_accepts_valid_record_forms(service, monkeypatch, make_response, xml):
    content, missing = run_export(service, monkeypatch, {"111": make_response(xml)}, "marcxml")
    assert ET.fromstring(content).findtext(f"{NS}record/{NS}title") == "A"
    assert missing == []


@pytest.mark.parametrize(
    "export_format, good, bad",
    [("marcxml", marcxml("Good").encode(), b"<broken"), ("marc", BINARY_RECORD, b"incomplete")],
)
def test_reports_failed_and_invalid_records(service, monkeypatch, make_response, export_format, good, bad):
    content, missing = run_export(
        service,
        monkeypatch,
        {"111": make_response(good), "222": make_response("not found", status=404), "333": make_response(bad)},
        export_format,
    )

    assert missing == ["222", "333"]
    assert content


def test_binary_marc_keeps_original_bytes(service, monkeypatch, make_response):
    content, missing = run_export(
        service,
        monkeypatch,
        {"111": make_response(BINARY_RECORD), "222": make_response(BINARY_RECORD + b"\n")},
        "marc",
    )

    assert content == BINARY_RECORD * 2
    assert missing == []


@pytest.fixture
def stub_handler(monkeypatch, service):
    async def allow(req):
        return {"roles": ["BPLOCLC.User"]}

    monkeypatch.setattr(handler, "validate_token", allow)
    monkeypatch.setattr(handler, "get_token_manager", lambda: None)
    monkeypatch.setattr(handler, "OCLCService", lambda token_manager: service)

    def set_result(content, missing):
        async def generate(numbers, export_format):
            return content, missing

        monkeypatch.setattr(service, "generate_xml", generate)

    return set_result


BODY = {"books": ["111", "222"], "format": "marc"}


def test_azure_handler_returns_exact_file_and_missing_numbers(stub_handler):
    stub_handler(BINARY_RECORD, ["222"])
    request = func.HttpRequest("POST", "/api/generate_xml", body=json.dumps(BODY).encode())
    response = asyncio.run(handler.main(request))
    data = json.loads(response.get_body())

    assert response.status_code == 200
    assert base64.b64decode(data["content_base64"]) == BINARY_RECORD
    assert data["missing"] == ["222"]


def test_handler_returns_error_when_every_record_is_missing(stub_handler):
    stub_handler(b"", ["111", "222"])
    request = func.HttpRequest("POST", "/api/generate_xml", body=json.dumps(BODY).encode())
    response = asyncio.run(handler.main(request))

    assert response.status_code == 404
    assert json.loads(response.get_body())["missing"] == ["111", "222"]


def test_fastapi_wrapper_returns_exact_file(stub_handler):
    from app import generate_xml

    async def receive():
        return {"type": "http.request", "body": json.dumps(BODY).encode(), "more_body": False}

    stub_handler(BINARY_RECORD, ["222"])
    request = Request({"type": "http", "method": "POST", "path": "/", "headers": []}, receive)
    response = asyncio.run(generate_xml(request))
    data = json.loads(response.body)

    assert response.status_code == 200
    assert base64.b64decode(data["content_base64"]) == BINARY_RECORD
    assert data["missing"] == ["222"]
