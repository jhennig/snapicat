# Client app

This doc covers the **Vite + React** client in **`apps/client`**. The snAPIcat server provides the built client pages and the API at one address, so staff only need a web browser.

---

## 1. Prerequisites

- **Node.js** 20 or later
- **Yarn 1** (or run `npm run build`, which uses the installed packages)

---

## 2. Build and run

To try the whole app, run `./run-demo.sh` from the repository root. It builds the client, starts the server in demo mode and serves both at http://127.0.0.1:8080/.

To work on the client with live reloading, start the demo server, then run:

```sh
cd apps/client
yarn install --frozen-lockfile --ignore-scripts
yarn dev
```

Open http://localhost:5174. The Vite dev server sends `/api` requests to the server at `127.0.0.1:8080`.

| Script | Command | Description |
|---|---|---|
| Dev server | `yarn dev` | Start the Vite dev server |
| Build | `yarn build` | Type-check, then build into `apps/client/dist` |
| Lint and format | `yarn lint` / `yarn format` | Biome |
| Check | `yarn ci` | Biome checks without changing files, as GitHub runs them |

The built pages use relative paths, so they work at any address, such as `https://server.example/snapicat/`.

---

## 3. Settings

All client settings are optional and are read when the client is built. To change them, copy `apps/client/.env.example` to `apps/client/.env`.

| Variable | Default | Purpose |
|---|---|---|
| `VITE_APP_TITLE` | `snAPIcat` | Title in the navigation bar and footer |
| `VITE_APP_NAME` | `snAPIcat` | Name on the access page |
| `VITE_BATCH_SIZE` | `100` | Rows sent to the server in each search request |
| `VITE_LOGOUT_URL` | none | Single sign-on logout address, such as `/Shibboleth.sso/Logout`. Without it, there's no Log out option |

---

## 4. Server

The client calls the API at `api/` next to the page. Every request includes the `X-Snapicat-Request: 1` header, which the server requires so other websites can't send requests using someone's sign-in. See [Server](./server.md).

---

## 5. Core logic and architecture

This section describes how the client is built so you can make targeted edits (auth, data, storage, pagination).

### 5.1 Sign-in (`src/context/authContext.tsx`)

- **The web server signs people in** with campus single sign-on before the app loads. The client never handles passwords or tokens.
- **On load,** `AuthProvider` calls `GET api/me` to find out who is signed in and whether this is demo mode or local testing. If the server refuses, the access page (`src/pages/Login.tsx`) shows the server's message, such as which username isn't allowed, with a **Try again** button.
- **Banners:** demo mode and local testing show a banner on every page (`src/components/ProtectedRoute.tsx`).
- **Log out** clears selections stored in the browser (`checked_rows`, `unchecked_rows` and `recent_queried_successful_rows`), then goes to `VITE_LOGOUT_URL`. It's only shown when that setting is set.
- **Expired sign-in:** if the server returns 401, the client asks the user to reload the page. Their data stays in the browser.

### 5.2 IndexedDB (Dexie)

The app uses **Dexie** (`src/lib/database.ts`) with a single database `BookOpsDatabase` and several tables:

| Table | Purpose |
|-------|---------|
| **`adv_unprocessed`** | Rows on the **query (home) page**: uploaded Excel data plus OCLC search results (original + retrieved columns). This is the main table for the “search” workflow. |
| **`processedData`** | Rows on the **Processed** page: records that have been “processed” from the query page and are used for MARC/MARCXML generation. |
| **`checked_rows`** | Which row IDs are currently **checked** (selected) per table name. Used to restore checkbox state and “process selected” behavior. |
| **`unchecked_rows`** | Which row IDs are explicitly **unchecked** (so we don’t re-check them when loading). |
| **`recent_queried_successful_rows`** | Row IDs that were successfully queried in the last run; used for UX (e.g. highlighting or batch behavior). |

On **Log out**, only `checked_rows`, `unchecked_rows`, and `recent_queried_successful_rows` are cleared; `adv_unprocessed` and `processedData` are left so data persists across “app logouts” until the user clears or resets.

### 5.3 LocalStorage

- **Column order:**  
  - `adv_unprocessed_columnOrder` — order of columns on the **query (home)** table.  
  - `processed_columnOrder` — order of columns on the **Processed** table.  
- **Theme:** `bookops-ui-theme` is used by the theme provider.

Column order is applied in the table components via `sortColumns()` in `src/lib/sort-columns.ts`, which respects “special” columns (e.g. `oclc_number`, `error`, `search_query`, `*_new` pairs) and merges stored order with current data columns.

### 5.4 SessionStorage and URL–pagination sync

- **Page size:** `homePageSize` and `processedPageSize` are stored in **sessionStorage** (values like 10, 25, 50, 100) via `src/lib/session-storage.ts` (`getPageSizeFromStorage`, `savePageSizeToStorage`). They control how many rows per page on the home and processed tables.
- **Last page on home:** `last_page_on_home` is stored in sessionStorage when the user leaves the home page (e.g. to go to Processed). When they come back, the app restores the page number so they land on the same page (better UX).
- **URL sync:** The **Query (home)** and **Processed** pages use `useSearchParams()` (e.g. `?page=2`). Changing page updates the URL with `setSearchParams({ page: ... }, { replace: true })`, and on load the app reads `page` from the URL and validates it against total pages and page size (from sessionStorage). So pagination is **URL-driven** and shareable, and sessionStorage holds page size and “last page on home” for smooth navigation.

### 5.5 Where to make edits

| Area | Main files |
|------|------------|
| Sign-in check, banners, Log out | `src/context/authContext.tsx`, `src/components/ProtectedRoute.tsx`, `src/pages/Login.tsx` |
| Client settings | `src/config/app.ts` |
| Query preview | `src/lib/use-query-preview.ts` |
| API client, interceptors, errors | `src/lib/api.ts` |
| IndexedDB schema and access | `src/lib/database.ts` |
| Session storage (page size, last page) | `src/lib/session-storage.ts` |
| Column ordering / sort logic | `src/lib/sort-columns.ts` |
| Search (batch, retries, cancellation) | `src/lib/mutations/use-search-books.ts` |
| Generate XML | `src/lib/mutations/use-generate-xml.ts` |
| Query (home) page, table, process flow | `src/pages/Home.tsx`, `src/components/BookDataTable.tsx`, `src/components/ExcelUpload.tsx` |
| Processed page, table, XML download | `src/pages/Processed.tsx`, `src/components/ProcessedDataTable.tsx` |
| Routes, protection | `src/App.tsx`, `src/components/ProtectedRoute.tsx` |
