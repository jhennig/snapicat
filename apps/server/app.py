"""snAPIcat web app: the API and the built client pages at one address.

Run it behind a web server that handles sign-in (see docs/server-installation.md), or try it
on your own computer with ./run-demo.sh.
"""

import logging
import os
from pathlib import Path
from typing import Any, Dict, Tuple

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

# Load settings from apps/server/.env if it exists. Settings already in the environment win.
try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).with_name(".env"))
except ImportError:
    pass

from src.generate_xml.handler import generate_xml
from src.preview_query.handler import preview_query
from src.search_books.handler import search_books
from src.shared import auth
from src.shared.services import demo_mode

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

auth.check_settings()
if os.environ.get("DEV_USER", "").strip():
    logger.warning("DEV_USER is set: sign-in is turned off. Only use this on your own computer.")
if demo_mode():
    logger.warning("DEMO_MODE is on: OCLC isn't contacted and every record is made up.")

app = FastAPI(title="snAPIcat", version="2.0.0", docs_url=None, redoc_url=None, openapi_url=None)


def _error(status_code: int, message: str) -> JSONResponse:
    return JSONResponse({"success": False, "error": message}, status_code=status_code)


@app.middleware("http")
async def require_sign_in(request: Request, call_next):
    """Check sign-in for every API request, and block forged requests from other websites"""
    if request.url.path.startswith("/api/"):
        try:
            request.state.user = auth.authenticate(request.headers)
        except auth.AuthError as e:
            return _error(e.status_code, e.message)
        if request.method != "GET" and request.headers.get(auth.REQUEST_HEADER) != "1":
            return _error(403, "This request didn't come from the snAPIcat pages.")
    return await call_next(request)


async def _json_body(request: Request) -> Any:
    try:
        return await request.json()
    except ValueError:
        return None


def _respond(result: Tuple[int, Dict[str, Any]]) -> JSONResponse:
    status_code, body = result
    return JSONResponse(body, status_code=status_code)


@app.get("/api/me")
async def me(request: Request):
    """Who is signed in, and whether this is a demo or local test"""
    user: auth.User = request.state.user
    return {"user": user.name, "demo": demo_mode(), "localTesting": user.local_testing}


@app.post("/api/search_books")
async def search_books_route(request: Request):
    return _respond(await search_books(await _json_body(request)))


@app.post("/api/generate_xml")
async def generate_xml_route(request: Request):
    return _respond(await generate_xml(await _json_body(request)))


@app.post("/api/preview_query")
async def preview_query_route(request: Request):
    return _respond(preview_query(await _json_body(request)))


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def unknown_api_route(path: str):
    return _error(404, "Not found")


@app.get("/health")
async def health():
    """Health check. It shows whether settings are present, never their values."""
    return {
        "status": "healthy",
        "demo": demo_mode(),
        "oclc_credentials": "configured" if os.environ.get("OCLC_WSKEY") and os.environ.get("OCLC_SECRET") else "missing",
        "sign_in": "local testing" if os.environ.get("DEV_USER", "").strip()
        else "configured" if os.environ.get("AUTH_PROXY_SECRET") else "missing",
    }


# The built client pages (apps/client/dist), served at the app's address
CLIENT_DIST = Path(os.environ.get("CLIENT_DIST", Path(__file__).resolve().parent.parent / "client" / "dist"))
if (CLIENT_DIST / "index.html").is_file():
    app.mount("/", StaticFiles(directory=CLIENT_DIST, html=True), name="client")
else:
    @app.get("/")
    async def client_not_built():
        return _error(503, f"The client pages aren't built. Run `npm run build` in apps/client (looked in {CLIENT_DIST}).")


if __name__ == "__main__":
    import uvicorn

    # Only this computer can connect unless HOST is changed. Behind Apache, keep 127.0.0.1.
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8080"))
    auto_reload = os.environ.get("AUTO_RELOAD", "false") == "true"

    print(f"Starting snAPIcat at http://{host}:{port}/")
    uvicorn.run("app:app", host=host, port=port, reload=auto_reload, log_level="info")
