# snAPIcat

> **This is a fork** of [boston-library/snapicat](https://github.com/boston-library/snapicat), originally published by Boston Public Library. It's maintained separately and uses the same [MIT License](LICENSE.txt). This fork replaces Microsoft Entra ID and Azure hosting with sign-in through the web server, and serves the whole app from one Python server.

**snAPIcat** is a web app for batch copy cataloging with the [OCLC WorldCat Metadata API](https://developer.api.oclc.org/wc-metadata-v2#/). Staff upload a spreadsheet, the app finds a WorldCat record for each row, and staff review the matches and download the records as MARC or MARCXML.

## What it does

- **Upload:** staff upload an Excel file. Columns named with OCLC index codes, such as `ti` (title) and `au` (author), are used for searching. Columns starting with `!` are kept but not searched.
- **Search:** the server searches OCLC for each row and returns the first result, with the original and retrieved values side by side. A custom query, such as `ti:{} AND au:{}`, can be used instead, and the page previews the exact search.
- **Process:** staff move the matches they accept to the Processed page.
- **Export:** the server downloads the full records and combines them into one MARC or MARCXML file. Records that can't be downloaded and repeated OCLC numbers are listed on the page.

**Matches must be reviewed by staff:** the app uses OCLC's first result and doesn't yet score how good a match is. Staff's spreadsheets and results are stored in their own browser, not on the server.

## Try it

You need Python 3.12 and Node.js 20 or later. From the repository root:

```sh
./run-demo.sh
```

Then open http://127.0.0.1:8080/. **Demo mode** doesn't need an OCLC key or sign-in. Every record is made up, so don't import the files it creates. It only accepts connections from your own computer.

## Install it on a server

The app runs behind Apache, which signs people in with campus single sign-on and passes their username to the app. The app never sees passwords. See [Server installation](docs/server-installation.md).

## How it's built

| Part | Technology |
|---|---|
| Client (`apps/client`) | React 19, TypeScript, Vite, TanStack Query, Dexie (IndexedDB), Tailwind CSS |
| Server (`apps/server`) | Python 3.12, FastAPI. Serves the API and the built client pages |
| Sign-in | Apache with campus single sign-on, such as Shibboleth |

## Documentation

| Doc | Contents |
|---|---|
| [Server installation](docs/server-installation.md) | Apache, single sign-on, the systemd service and security notes |
| [Server](docs/server.md) | Settings, tests, sign-in checks and how OCLC searches and exports work |
| [Client](docs/client.md) | Building and developing the client, and where data is stored in the browser |
| [Contributing](docs/contribution.md) | Branch names, commit messages and Biome |

GitHub runs the server tests, the client lint check and the client build for each pull request (`.github/workflows/test.yml`).
