# Server

The server in **`apps/server`** is a Python 3.12 [FastAPI](https://fastapi.tiangolo.com/) app (`app.py`). It provides the API and the built client pages at one address. Run all commands from `apps/server`.

- To try it without an OCLC key or sign-in, run `./run-demo.sh` from the repository root.
- To install it on a server behind Apache and campus single sign-on, see [Server installation](./server-installation.md).

---

## 1. Set up

```sh
cd apps/server
python3.12 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then edit .env; it's git-ignored
python app.py
```

`app.py` loads `apps/server/.env`. Settings already in the environment take priority, which is how `run-demo.sh` and the systemd service set them.

---

## 2. Settings

| Setting | Default | Purpose |
|---|---|---|
| `OCLC_WSKEY`, `OCLC_SECRET` | none | OCLC WorldCat Metadata API key and secret. Not needed in demo mode |
| `AUTH_PROXY_SECRET` | none | Long random value the web server sends in the `X-Proxy-Secret` header. **Without it, no one can use the app** (unless `DEV_USER` is set) |
| `AUTH_USER_HEADER` | `X-Remote-User` | Header with the signed-in username |
| `AUTH_GROUPS_HEADER` | `X-Remote-Groups` | Header with the user's groups, separated by `;` or `,` |
| `ALLOWED_USERS` | none | Comma-separated usernames, compared without regard to case. `*` allows everyone the web server signs in |
| `ALLOWED_GROUPS` | none | Comma-separated groups. If both lists are empty, **no one** can use the app |
| `DEV_USER` | none | **Local testing only.** Turns off sign-in and signs everyone in as this user. The app refuses to start if `AUTH_PROXY_SECRET` is also set |
| `DEMO_MODE` | `false` | `true` uses made-up OCLC records and never contacts OCLC |
| `HOST`, `PORT` | `127.0.0.1`, `8080` | Where the app listens. Keep `127.0.0.1` behind a web server |
| `AUTO_RELOAD` | `false` | Reload when code changes. Development only |
| `CLIENT_DIST` | `../client/dist` | Folder with the built client pages |

---

## 3. Dependencies and tests

Run these commands from `apps/server` with the virtual environment active.

- `requirements.in` lists the direct dependencies. `requirements.txt` pins exact versions of these and everything they need.
- `requirements-dev.in` and `requirements-dev.txt` do the same for the test tools.

Don't edit the `.txt` files by hand. To change a dependency, edit its `.in` file, then use Python 3.12 to regenerate both `.txt` files. Add `--upgrade` to both `pip-compile` commands to move to newer versions.

```sh
pip install pip-tools
pip-compile --strip-extras requirements.in
pip-compile --strip-extras requirements-dev.in
```

To run the tests:

```sh
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest
```

The tests use made-up data and block network calls made through `requests`, so they don't need OCLC credentials. Tests marked `known_issue` record **current behavior that is a known problem**, not how the app should work. When you fix a problem, update its test to expect the correct result and remove the marker. To list them, run `python -m pytest -m known_issue --collect-only -q`.

---

## 4. How it works

### 4.1 Requests

| Endpoint | Purpose |
|---|---|
| `GET /api/me` | Who is signed in, and whether this is demo mode or local testing |
| `POST /api/search_books` | Search OCLC for each row and return brief-record results |
| `POST /api/preview_query` | Show the query a search would send for one row, without contacting OCLC |
| `POST /api/generate_xml` | Combine full records into one MARC or MARCXML file |
| `GET /health` | Shows whether OCLC credentials and sign-in are set up, never their values |
| `GET /` | The client pages |

### 4.2 Sign-in (`src/shared/auth.py`)

Every `/api/` request is checked in `app.py`:

1. **Signed-in user:** the request must include `X-Proxy-Secret` matching `AUTH_PROXY_SECRET`. Only then does the app trust the username and groups headers, which the web server sets after campus single sign-on. Anyone who can connect to the app directly could otherwise claim to be anyone.
2. **Allowed:** the user must be in `ALLOWED_USERS` or `ALLOWED_GROUPS`. If not, the error message includes the username the web server sent, so an administrator can add it.
3. **From the app's pages:** requests other than `GET` must include `X-Snapicat-Request: 1`. Browsers don't let other websites add that header, so another site can't send requests using someone's sign-in.

### 4.3 OCLC access

- **`OCLCTokenManager`** (`src/shared/oclc_token_manager.py`) gets OCLC API tokens using `OCLC_WSKEY` and `OCLC_SECRET`. One token manager is shared by the server process, and its token is reused until shortly before it expires.
- **`OCLCService`** (`src/shared/oclc_service.py`) makes the OCLC calls:
  - **`batch_search(criteria_list, append_query, sorting_order, isRefining)`** splits the list into batches (size from `src/shared/constants.BATCH_SIZE`, e.g. 100), and for each batch runs **`_search_single_record`** per item (with bounded concurrency). It returns a list of results and the latest **API usage remaining** (from response header `x-ratelimit-remaining-day`).
  - **`_search_single_record`** builds the query via **`_build_search_query`** (using criteria + optional `append_query` with placeholders like `ti:{}`), calls `GET .../search/brief-bibs?q=...&orderBy=...` with the Bearer token from the token manager, and parses the response with **`_parse_search_response`**. On 401 it retries (token refresh is handled by the caller/token manager). On 429 (rate limit) it returns a special status so the caller can stop.
  - **Query building:** Criteria keys are OCLC index codes such as `ti` and `au`. Keys can include an operator, such as `AND au:`. **Spreadsheet values are always cleaned the same way:** quotation marks, brackets, `:`, `=`, `*`, `?`, `!`, `\`, `^`, `~` and the words AND, OR and NOT become spaces, so values are searched as plain text. `#`, `+` and `&` are kept and URL-encoded. Custom queries keep what staff typed. Placeholders can be `ti:{}`, `ti:"{}"` or `ti:{Column name}`. Blank placeholders are removed. Unmatched quotation marks or parentheses, unknown columns and misplaced `{}` return an error for each row. If a custom query starts with `AND`, `OR` or `NOT`, it's added to the row's own search. Rows with nothing to search for are skipped and show an error. If a row's first value is in a field that can't start an OCLC query, such as `yr`, another field such as the title is moved to the front. If the row has no other field, it's skipped. `kw:book AND` is only added when reordering would change the meaning, with `OR` or `NOT` keys, and for complete custom queries without `OR` outside quotation marks.
  - **`preview_query(row, custom_query)`** returns the query a search would send for one row, using the same code. The `POST /api/preview_query` endpoint uses it for the client's preview and doesn't contact OCLC.
  - **Response parsing:** The first brief record is mapped back to a flat structure with original criteria fields plus “retrieved” fields (e.g. `ti_new`, `oclc_number`), and optional `error` for no-results or API errors.
  - **`generate_xml(oclc_numbers, format_type)`** fetches each record from `GET .../manage/bibs/{oclc_number}` and checks that it's usable. It returns the combined file as bytes, plus a list of missing OCLC numbers. Binary MARC is never decoded as text.
- **Demo mode** (`src/shared/demo_oclc.py`) replaces only the two methods that contact OCLC, `_send_search` and `_fetch_record`, with made-up records. About 1 search in 6 finds nothing, and records whose OCLC number ends in 7 can't be downloaded, so you can see how errors and missing records look.

### 4.4 Where to make edits

| Area | File |
|---|---|
| Routes, sign-in check, serving pages | `app.py` |
| Sign-in rules | `src/shared/auth.py` |
| Search request handling | `src/search_books/handler.py` |
| Export request handling | `src/generate_xml/handler.py` |
| Query preview | `src/preview_query/handler.py` |
| OCLC searches, query building, exports | `src/shared/oclc_service.py` |
| OCLC tokens | `src/shared/oclc_token_manager.py` |
| Demo records | `src/shared/demo_oclc.py` |
| Constants and messages | `src/shared/constants.py` |
