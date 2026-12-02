"""Tests for OCLC searches."""

import asyncio
import json
from urllib.parse import parse_qs, urlsplit

import pytest
import requests

from src.shared.oclc_service import QueryError


@pytest.mark.parametrize(
    "criteria, custom_query, expected",
    [
        ({"rowId": 1, "ti": "Dune", "au": "Herbert", "!barcode": "123"}, "", "ti:Dune AND au:Herbert"),
        ({"ti": "Dune", "au": "  "}, "", "ti:Dune"),
        ({"yr": "1965", "ti": "Dune", "au": "Herbert"}, "", "ti:Dune AND yr:1965 AND au:Herbert"),
        ({"ti": "War & Peace"}, "", "ti:War %26 Peace"),
        ({"ti": "Dune", "au": "Herbert"}, "ti:{} AND au:{}", "ti:Dune AND au:Herbert"),
    ],
    ids=["joins-fields", "skips-blank", "restricted-first-field", "encodes-ampersand", "fills-placeholders"],
)
def test_builds_query(service, criteria, custom_query, expected):
    assert service._build_search_query(criteria, custom_query) == expected


@pytest.mark.parametrize(
    "criteria, custom_query, expected",
    [
        ({"ti": "Dune"}, "ti:{} AND au:{}", "ti:Dune"),
        ({"ti": "Dune"}, "au:{} AND ti:{}", "ti:Dune"),
        ({"ti": "Dune"}, "bn:{} OR ti:{}", "ti:Dune"),
        ({"ti": "Dune"}, "ti:{} NOT au:{}", "ti:Dune"),
        ({"ti": "Dune"}, "ti:{} AND NOT au:{}", "ti:Dune"),
        ({"ti": "Dune"}, "(bn:{} OR in:{}) AND ti:{}", "ti:Dune"),
        ({"ti": "Dune", "in": "1"}, "(bn:{} OR in:{}) AND ti:{}", "(in:1) AND ti:Dune"),
        ({"ti": "Dune"}, "ti:{} & au:{}", "ti:Dune"),
        ({"ti": "This AND (That)"}, "ti:{} AND au:{}", "ti:This That"),
    ],
)
def test_removes_blank_placeholders(service, criteria, custom_query, expected):
    assert service._build_search_query(criteria, custom_query) == expected


@pytest.mark.parametrize(
    "criteria, custom_query",
    [
        ({"rowId": 1, "!barcode": "123"}, ""),
        ({"ti": " ", "au": None}, ""),
        ({"search_query": "ti:Old search"}, ""),
        ({"ti": ""}, "ti:{} AND la:eng"),
        ({"ti": ""}, "AND la:eng"),
        ({"au": "Herbert"}, "ti:{} NOT au:{}"),
        ({"NOT au:": "Herbert"}, ""),
        ({"yr": "1965"}, ""),
    ],
)
def test_skips_rows_with_nothing_safe_to_search(service, criteria, custom_query):
    assert service._build_search_query(criteria, custom_query) == ""


def test_skipped_row_shows_error_without_contacting_oclc(service):
    results, _ = asyncio.run(service.batch_search([{"rowId": 7, "!barcode": "123"}], "", "bestMatch", False))
    assert results[0]["error"] == "Not searched: this row has no usable search values"
    assert results[0]["rowId"] == 7
    assert results[0]["!barcode"] == "123"


@pytest.mark.parametrize(
    "custom_query, expected",
    [
        ("ti:Emma OR au:Austen", "ti:Emma OR au:Austen"),
        ("ti:Emma NOT au:Austen", "ti:Emma NOT au:Austen"),
        ('(ti:"Emma" OR ti:Persuasion) AND au:Austen', '(ti:"Emma" OR ti:Persuasion) AND au:Austen'),
        ("ti:Emma & au:Austen", "ti:Emma AND au:Austen"),
        ("ti:Emma &itemSubType=book-printbook", "ti:Emma &itemSubType=book-printbook"),
        ("yr:1815 AND ti:Emma", "kw:book AND yr:1815 AND ti:Emma"),
        ("yr:1815 OR ti:Emma", "yr:1815 OR ti:Emma"),
        ("NOT la:fre", "ti:Dune NOT la:fre"),
        ("AND au:{}", "ti:Dune"),
    ],
)
def test_keeps_custom_query_meaning(service, custom_query, expected):
    assert service._build_search_query({"ti": "Dune"}, custom_query) == expected


def test_weak_fields_are_still_searched(service):
    """Language and year alone can match unrelated records; confidence scores should flag these."""
    assert service._build_search_query({"yr": "1965", "la": "eng"}, "") == "la:eng AND yr:1965"


def test_restricted_first_field_with_or_keeps_order(service):
    query = service._build_search_query({"yr": "1965", "OR ti:": "Dune"}, "")
    assert query == "kw:book AND yr:1965 OR ti:Dune"


def test_accepts_documented_operator_keys(service):
    criteria = {"ti:": "Dune", "AND au:": "Herbert", "OR bn:": "123", "NOT la:": "fre"}
    assert service._build_search_query(criteria, "") == "ti:Dune AND au:Herbert OR bn:123 NOT la:fre"
    assert service._build_search_query(criteria, "au:{}") == "au:Herbert"


@pytest.mark.parametrize(
    "title, expected",
    [
        ('The "Best" Book', "ti:The Best Book"),
        ('Moby-Dick, or, "The Whale', "ti:Moby-Dick, , The Whale"),
        ("Dune (Book 1)", "ti:Dune Book 1"),
        ("Dune (Book 1", "ti:Dune Book 1"),
        ("[Map of Boston]", "ti:Map of Boston"),
        ("Selected poems [sound recording]", "ti:Selected poems sound recording"),
        ("War AND Peace", "ti:War Peace"),
        ("To be or not to be", "ti:To be to be"),
        ("Dune: a novel", "ti:Dune a novel"),
        ("Who's afraid? *", "ti:Who's afraid"),
        ("Android", "ti:Android"),
        ("C# & C++", "ti:C# %26 C++"),
    ],
)
@pytest.mark.parametrize("custom_query", ["", "ti:{}"])
def test_cleans_spreadsheet_values_the_same_way(service, title, custom_query, expected):
    query = service._build_search_query({"ti": title}, custom_query)
    assert query.replace("%23", "#").replace("%2B", "+") == expected


@pytest.mark.parametrize(
    "custom_query, expected",
    [
        ('ti:"{}"', 'ti:"Dune a novel"'),
        ("ti:{Main Title}", "ti:Dune a novel"),
        ('ti:"{Main Title}" AND au:{}', 'ti:"Dune a novel" AND au:Herbert'),
        ("ti:{} and au:{Missing value}", "ti:Dune a novel"),
        ('ti:{} AND pb:"Smith OR Jones"', 'ti:Dune a novel AND pb:"Smith OR Jones"'),
    ],
)
def test_supports_quoted_and_named_placeholders(service, custom_query, expected):
    criteria = {"ti": "Dune: a novel", "Main Title": "Dune: a novel", "au": "Herbert", "Missing value": ""}
    assert service._build_search_query(criteria, custom_query) == expected


@pytest.mark.parametrize(
    "custom_query, message",
    [
        ('ti:"Emma', "unmatched quotation mark"),
        ("(ti:{} OR au:{}", "unmatched parenthesis"),
        ("ti:{}) AND (au:{}", "unmatched parenthesis"),
        ("ti:{Not a column}", "aren't in the data: Not a column"),
        ("{} AND la:eng", "directly after a field"),
    ],
)
def test_reports_unusable_custom_queries(service, custom_query, message):
    with pytest.raises(QueryError, match=message):
        service._build_search_query({"ti": "Dune"}, custom_query)


def test_unusable_custom_query_shows_error_without_contacting_oclc(service):
    results, _ = asyncio.run(service.batch_search([{"rowId": 1, "ti": "Dune"}], 'ti:"{}', "bestMatch", False))
    assert "unmatched quotation mark" in results[0]["error"]


def test_restricted_first_field_ignores_or_inside_quotation_marks(service):
    query = service._build_search_query({}, 'yr:1815 AND ti:"Emma OR Persuasion"')
    assert query == 'kw:book AND yr:1815 AND ti:"Emma OR Persuasion"'


def test_preview_matches_search_and_does_not_change_row(service):
    row = {"ti": "Dune: a novel", "search_query": "old"}
    assert service.preview_query(row, "ti:{}") == {"query": "ti:Dune a novel", "error": ""}
    assert service.preview_query({"ti": ""}, "") == {
        "query": "",
        "error": "Not searched: this row has no usable search values",
    }
    assert service.preview_query(row, 'ti:"') == {
        "query": "",
        "error": "Check the custom query: it has an unmatched quotation mark",
    }
    assert row == {"ti": "Dune: a novel", "search_query": "old"}


def test_retries_and_repeat_searches_send_the_same_query(service, monkeypatch):
    urls = []

    def fail(session, request, **kwargs):
        urls.append(request.url)
        raise requests.ConnectionError("made-up failure")

    monkeypatch.setattr(requests.Session, "send", fail)
    service._retry_delay = 0
    criteria = {"rowId": 1, "ti": "Dune"}
    for _ in range(2):
        asyncio.run(service.batch_search([criteria], "", "bestMatch", False))

    assert len(urls) == 6
    assert len(set(urls)) == 1
    assert "search_query" not in urls[0]


@pytest.mark.parametrize("custom_query", ["", "ti:{}"])
def test_special_characters_stay_in_the_search(service, monkeypatch, make_response, custom_query):
    urls = []

    def send(session, request, **kwargs):
        urls.append(request.url)
        return make_response('{"numberOfRecords": 0}')

    monkeypatch.setattr(requests.Session, "send", send)
    asyncio.run(service.batch_search([{"ti": "C# & C++"}], custom_query, "bestMatch", False))

    params = parse_qs(urlsplit(urls[0]).query)
    assert params == {"q": ["ti:C# & C++"], "orderBy": ["bestMatch"]}


def test_typed_hash_does_not_cut_off_search(service, monkeypatch, make_response):
    urls = []

    def send(session, request, **kwargs):
        urls.append(request.url)
        return make_response('{"numberOfRecords": 0}')

    monkeypatch.setattr(requests.Session, "send", send)
    asyncio.run(service.batch_search([{"rowId": 1}], "ti:C# programming", "bestMatch", False))
    assert parse_qs(urlsplit(urls[0]).query) == {"q": ["ti:C# programming"], "orderBy": ["bestMatch"]}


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
