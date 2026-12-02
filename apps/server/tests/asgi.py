"""Send a request to the app without a network, so the tests don't need an HTTP client package."""

import asyncio
import json


def call(app, method, path, headers=None, body=None):
    if isinstance(body, (dict, list)):
        body = json.dumps(body).encode()
    messages = []
    received = False

    async def receive():
        nonlocal received
        if received:
            # Stay connected until the app finishes, like a real browser
            await asyncio.Event().wait()
        received = True
        return {"type": "http.request", "body": body or b"", "more_body": False}

    async def send(message):
        messages.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", 8080),
    }
    asyncio.run(app(scope, receive, send))
    start = next(m for m in messages if m["type"] == "http.response.start")
    content = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    return start["status"], content
