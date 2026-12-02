"""Tests for MARC exports. The records are made up."""

import asyncio
import base64
import json
import xml.etree.ElementTree as ET

import pytest
import requests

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
def stub_service(monkeypatch, service):
    monkeypatch.setattr(handler, "get_oclc_service", lambda: service)

    def set_result(content, missing):
        async def generate(numbers, export_format):
            return content, missing

        monkeypatch.setattr(service, "generate_xml", generate)

    return set_result


BODY = {"books": ["111", "222"], "format": "marc"}


def test_handler_returns_exact_file_and_missing_numbers(stub_service):
    stub_service(BINARY_RECORD, ["222"])
    status, data = asyncio.run(handler.generate_xml(BODY))

    assert status == 200
    assert base64.b64decode(data["content_base64"]) == BINARY_RECORD
    assert data["missing"] == ["222"]
    # The response must survive being sent as JSON
    assert json.loads(json.dumps(data)) == data


def test_handler_returns_error_when_every_record_is_missing(stub_service):
    stub_service(b"", ["111", "222"])
    status, data = asyncio.run(handler.generate_xml(BODY))

    assert status == 404
    assert data["missing"] == ["111", "222"]
