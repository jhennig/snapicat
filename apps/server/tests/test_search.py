"""Characterization tests: how OCLC searches work today."""

import asyncio
import json

import pytest
import requests


@pytest.mark.parametrize(
    "criteria, custom_query, expected",
    [
        ({"rowId": 1, "ti": "Dune", "au": "Herbert", "!barcode": "123"}, "", "ti:Dune AND au:Herbert"),
        ({"ti": "Dune", "au": "  "}, "", "ti:Dune"),
        ({"yr": "1965"}, "", "kw:book AND yr:1965"),
        ({"ti": "War & Peace"}, "", "ti:War %26 Peace"),
        ({"ti": "Dune", "au": "Herbert"}, "ti:{} AND au:{}", "ti:Dune AND au:Herbert"),
    ],
    ids=["joins-fields", "skips-blank", "restricted-first-field", "encodes-ampersand", "fills-placeholders"],
)
def test_builds_query(service, criteria, custom_query, expected):
    assert service._build_search_query(criteria, custom_query) == expected


@pytest.mark.known_issue
def test_row_without_search_values_searches_for_kw_book(service):
    """Should skip the row: this can return an unrelated record."""
    assert service._build_search_query({"rowId": 1, "!barcode": "123"}, "") == "kw:book"


@pytest.mark.known_issue
def test_missing_placeholder_value_leaves_empty_term(service):
    """Should not send a search term with no value."""
    assert service._build_search_query({"ti": "Dune"}, "ti:{} AND au:{}") == "ti:Dune AND au:"


@pytest.mark.known_issue
def test_custom_query_without_placeholders_changes_or_to_and(service):
    """Should keep the OR the user typed."""
    assert service._build_search_query({}, "ti:Emma OR au:Austen") == "ti:Emma AND au:Austen"


@pytest.mark.known_issue
def test_documented_operator_keys_build_invalid_query(service):
    """The SearchRequestDTO example uses this key format, but it doesn't work."""
    query = service._build_search_query({"ti:": "Dune", "AND au:": "Herbert"}, "")
    assert query == "ti::Dune AND AND au::Herbert"


def run_search(service, monkeypatch, response, criteria):
    monkeypatch.setattr(requests.Session, "send", lambda *args, **kwargs: response)
    return asyncio.run(service.batch_search([criteria], "", "bestMatch", False))


@pytest.mark.known_issue
def test_search_always_uses_first_candidate(service, monkeypatch, make_response):
    """Should compare candidates: here the second one has the matching ISBN."""
    body = json.dumps(
        {
            "numberOfRecords": 2,
            "briefRecords": [
                {"oclcNumber": "111", "title": "Example title", "isbns": ["wrong-isbn"]},
                {"oclcNumber": "222", "title": "Example title", "isbns": ["right-isbn"]},
            ],
        }
    )
    results, remaining = run_search(
        service, monkeypatch, make_response(body), {"rowId": 7, "bn": "right-isbn", "!barcode": "123"}
    )

    assert results[0]["oclc_number"] == "111"
    assert results[0]["bn_new"] == "wrong-isbn"
    assert results[0]["rowId"] == 7
    assert results[0]["!barcode"] == "123"
    assert remaining == "100"


def test_no_results_returns_error_and_keeps_row_data(service, monkeypatch, make_response):
    results, remaining = run_search(
        service,
        monkeypatch,
        make_response('{"numberOfRecords": 0}'),
        {"rowId": 7, "ti": "Missing title", "!barcode": "123"},
    )

    assert results[0]["oclc_number"] == ""
    assert results[0]["error"] == "No records found for the provided criteria"
    assert results[0]["rowId"] == 7
    assert results[0]["!barcode"] == "123"
    assert remaining == "100"
