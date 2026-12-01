"""Characterization tests: how MARC exports work today."""

import asyncio

import pytest
import requests

RECORD_END = "\x1d"


def marcxml(title):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<record xmlns="http://www.loc.gov/MARC21/slim"><title>{title}</title></record>'
    )


def run_export(service, monkeypatch, responses, export_format):
    def fake_get(url, **kwargs):
        return responses[url.rsplit("/", 1)[-1]]

    monkeypatch.setattr(requests, "get", fake_get)
    return asyncio.run(service.generate_xml(list(responses), export_format))


def test_marcxml_combines_records_in_requested_order(service, monkeypatch, make_response):
    output = run_export(
        service,
        monkeypatch,
        {
            "222": make_response(marcxml("Café"), content_type="application/marcxml+xml; charset=utf-8"),
            "111": make_response(marcxml("Second"), content_type="application/marcxml+xml; charset=utf-8"),
        },
        "marcxml",
    )

    assert output.count("<?xml") == 1
    assert output.count("<record") == 2
    assert output.index("Café") < output.index("Second")
    assert output.endswith("</collection>")


@pytest.mark.known_issue
def test_failed_record_is_left_out_without_warning(service, monkeypatch, make_response):
    """Should tell the user which records are missing."""
    output = run_export(
        service,
        monkeypatch,
        {
            "111": make_response(marcxml("First"), content_type="application/marcxml+xml; charset=utf-8"),
            "222": make_response("not found", status=404),
        },
        "marcxml",
    )

    assert output.count("<record") == 1
    assert "222" not in output


@pytest.mark.known_issue
def test_binary_marc_is_text_with_newline_after_each_record(service, monkeypatch, make_response):
    """Should return the original bytes. Placeholder records, not full MARC."""
    records = {"111": f"first{RECORD_END}", "222": f"second{RECORD_END}"}
    output = run_export(
        service,
        monkeypatch,
        {
            number: make_response(record, content_type="application/marc; charset=utf-8")
            for number, record in records.items()
        },
        "marc",
    )

    assert isinstance(output, str)
    assert output == f"first{RECORD_END}\nsecond{RECORD_END}\n"
