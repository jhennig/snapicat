"""Made-up OCLC responses for trying the app without an OCLC key.

Turned on with DEMO_MODE=true. Nothing here contacts OCLC, and every record is made up.
Results depend only on the search, so the same search always gives the same results:

- About 1 search in 6 finds nothing, to show how errors look.
- Records whose OCLC number ends in 7 can't be downloaded, to show how missing records are reported.
"""

import hashlib
import json
import re
from typing import Dict, List
from urllib.parse import parse_qs, urlsplit
from xml.sax.saxutils import escape

import requests

from src.shared.oclc_service import OCLCService

# Titles of made-up records found by earlier searches, so downloads show the same title
_titles: Dict[str, str] = {}
_MAX_TITLES = 10_000


class DemoTokenManager:
    def get_shared_token(self) -> str:
        return "demo-token"

    def invalidate(self) -> None:
        pass


def _number(text: str) -> int:
    return int(hashlib.sha256(text.encode()).hexdigest()[:12], 16)


def _field(query: str, code: str) -> str:
    match = re.search(rf'\b{code}[:=]\s*("?)(.+?)\1(?=\s+(?:AND|OR|NOT)\s|\s*\)|$)', query, re.IGNORECASE)
    return match.group(2).strip() if match else ""


def _response(status: int, body: bytes, content_type: str) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response._content = body
    response.headers["Content-Type"] = content_type
    response.headers["x-ratelimit-remaining-day"] = "50000"
    return response


def brief_records(query: str) -> List[dict]:
    """Return 0 to 3 made-up brief records for a search"""
    seed = _number(query)
    if seed % 6 == 0:
        return []

    title = _field(query, "ti") or "Demo record"
    author = _field(query, "au") or "Demo, Author"
    isbn = _field(query, "bn")
    year = str(1950 + seed % 70)
    records = []
    for index in range(1 + seed % 3):
        oclc_number = str(10_000_000 + (seed + index * 7_919) % 90_000_000)
        edition = ["", "2nd ed.", "3rd ed."][index]
        records.append({
            "oclcNumber": oclc_number,
            "title": f"{title} (demo record)",
            "creator": author,
            "date": year,
            "machineReadableDate": year,
            "language": "eng",
            "generalFormat": "Book",
            "specificFormat": "PrintBook",
            "edition": edition,
            "publisher": "Demo Press",
            "publicationPlace": "Nowhere",
            "isbns": [isbn] if isbn and index == 0 else [],
        })
        if len(_titles) < _MAX_TITLES:
            _titles[oclc_number] = records[-1]["title"]
    return records


def marcxml_record(oclc_number: str, title: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<record xmlns="http://www.loc.gov/MARC21/slim">'
        "<leader>00000nam a2200000 a 4500</leader>"
        f'<controlfield tag="001">{escape(oclc_number)}</controlfield>'
        '<datafield tag="245" ind1="1" ind2="0">'
        f'<subfield code="a">{escape(title)}</subfield>'
        "</datafield>"
        '<datafield tag="500" ind1=" " ind2=" ">'
        '<subfield code="a">Made-up demo record. Do not import.</subfield>'
        "</datafield>"
        "</record>"
    ).encode("utf-8")


def marc_record(oclc_number: str, title: str) -> bytes:
    """Build a binary MARC 21 record (ISO 2709) with UTF-8 text"""
    fields = [
        ("001", oclc_number),
        ("245", f"10\x1fa{title}"),
        ("500", "  \x1faMade-up demo record. Do not import."),
    ]
    directory = b""
    data = b""
    for tag, content in fields:
        field = content.encode("utf-8") + b"\x1e"
        directory += f"{tag}{len(field):04d}{len(data):05d}".encode()
        data += field
    directory += b"\x1e"
    base = 24 + len(directory)
    total = base + len(data) + 1
    leader = f"{total:05d}nam a22{base:05d} a 4500".encode()
    return leader + directory + data + b"\x1d"


class DemoOCLCService(OCLCService):
    def __init__(self):
        super().__init__(DemoTokenManager())
        self._retry_delay = 0

    async def _send_search(self, url: str, headers: Dict[str, str]) -> requests.Response:
        query = parse_qs(urlsplit(url).query).get("q", [""])[0]
        records = brief_records(query)
        body = {"numberOfRecords": len(records), "briefRecords": records}
        return _response(200, json.dumps(body).encode(), "application/json")

    async def _fetch_record(self, oclc_number: str, headers: Dict[str, str]) -> requests.Response:
        if oclc_number.endswith("7"):
            return _response(404, b'{"title": "Not found (demo)"}', "application/json")
        title = _titles.get(oclc_number, f"Demo record {oclc_number}")
        if headers.get("Accept") == "application/marc":
            return _response(200, marc_record(oclc_number, title), "application/marc")
        return _response(200, marcxml_record(oclc_number, title), "application/marcxml+xml")
