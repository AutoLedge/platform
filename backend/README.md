# Backend

Python API for the platform, managed with [uv](https://docs.astral.sh/uv/). The `dev` script is defined in `pyproject.toml` and starts the server in development mode.

## Contents

- [Prerequisites](#prerequisites)
- [Environment variables](#environment-variables)
- [Setup](#setup)
- [Running](#running)
- [API structure and auth](#api-structure-and-auth)
- [Plaid (Sandbox)](#plaid-sandbox)
- [Invoices and invoice files](#invoices-and-invoice-files)
- [Reconciliation](#reconciliation)
- [Cash forecast](#cash-forecast)
- [Code quality](#code-quality)
- [Testing](#testing)
- [Database migrations](#database-migrations)

## Prerequisites

| Requirement | Notes |
| --- | --- |
| [uv](https://docs.astral.sh/uv/) | Manages the Python version, virtual environment and dependencies |
| Python | Version is pinned in `.python-version`; `uv` installs it automatically when needed |
| Database | A reachable database for `DATABASE_URL` |

### Installing uv (Windows, Scoop)

Install [Scoop](https://scoop.sh/) if it is not already available, then run this in PowerShell:

```powershell
scoop install uv
uv --version
```

## Environment variables

> **Required.** The backend will not start unless these variables are set. Settings are validated at startup (see `src/autoledge/core/config.py`), so a missing value fails immediately.

Copy `.env.development.example` to `.env.development` in the `backend` directory and fill in the values

`APP_ENV` (set by `uv run dev` / `uv run prod`) picks `.env.development` or `.env.production` from the `backend` folder, wherever the command runs from. Real environment variables override the file.

> Upgrading from a single `.env`? Rename it to `.env.development` and add `SUPABASE_URL`.

| Variable | Type | Description |
| --- | --- | --- |
| `APP_ENV` | string | `development` (default) or `production`. Set by the run scripts; rarely set by hand |
| `ENVIRONMENT` | string | `development` or `production`; must match `APP_ENV` |
| `DEBUG` | boolean | Enables debug behaviour (`true` / `false`); must be `false` in production |
| `DATABASE_URL` | secret | Supabase session pooler connection string (Supabase → Connect → Session pooler); URL-encode special characters in the password |
| `SUPABASE_URL` | string | Supabase project URL, same as the frontend's `VITE_SUPABASE_URL` |
| `SUPABASE_SECRET_KEY` | secret | **Backend only.** A Supabase secret key (`sb_secret_…`), used only to reach Storage for invoice files. Never a `VITE_` variable. See [Invoices and invoice files](#invoices-and-invoice-files) |
| `CORS_ORIGINS` | string | Comma-separated browser origins allowed to call the API. Defaults to the Vite dev server; required in production, with no localhost |
| `PLAID_TOKEN_ENCRYPTION_KEY` | secret | Fernet key used to encrypt Plaid access tokens. Generate with the command in `.env.development.example`; use a different key per environment |
| `PLAID_CLIENT_ID` | string | Plaid client id (Plaid Dashboard → Keys); the same in every environment |
| `PLAID_SECRET` | secret | Plaid secret for this environment: the **Sandbox** secret in development, the Production secret in production |
| `PLAID_COUNTRY_CODES` | string | Comma-separated countries offered in Plaid Link. Defaults to `CA,US` |
| `PLAID_WEBHOOK_URL` | string | Where Plaid sends webhooks; `https://` only. Leave unset in day-to-day development |

Sandbox keys come from the [Plaid Dashboard](https://dashboard.plaid.com/developers/keys)'s **Keys** page: copy the client id and the Sandbox secret into `.env.development`. Development always talks to Plaid Sandbox.

See `.env.development.example` and `.env.production.example` for every variable with a placeholder value.

Never commit `.env.development`, `.env.production` or real credentials.

### Connection budget

The API connects through Supabase's **session pooler**, where every connection the app holds uses one of the project's database connections (shared with the dashboard, migrations and every other running copy of the app). Each API process holds at most 10 (`pool_size=5` + `max_overflow=5` in `src/autoledge/db/session.py`), so:

> instances × uvicorn workers × 10 must stay well under the project's connection limit (Supabase → Database → Settings).

Raise the pool sizes, or add workers or instances, only after checking that sum.

## Setup

Run these from the `backend` directory.

1. Optionally install the pinned Python version up front:

   ```powershell
   uv python install
   ```

2. Install dependencies:

   ```powershell
   uv sync
   ```

   This creates `.venv` if needed and installs the packages from `pyproject.toml`, pinned by `uv.lock`. Re-run it whenever dependencies change.

## Running

Start the development server:

```powershell
uv run dev
```

| | |
| --- | --- |
| URL | `http://127.0.0.1:8000` |
| OpenAPI schema | `http://127.0.0.1:8000/openapi.json` |
| Reload | Automatic on code changes |

The OpenAPI schema is what the frontend uses to generate its API types (see `../frontend/README.md`).

### Production

```powershell
uv run prod
```

Reads `.env.production` or the host's environment variables, binds `0.0.0.0` on port `PORT` (default 8000), no reload.

It refuses to start if `DEBUG=true`, if `ENVIRONMENT` isn't `production`, or if `CORS_ORIGINS` is empty or contains localhost.

## API structure and auth

- Routes live in `src/autoledge/api/routes/`, one module per resource, each with a `router` included in `src/autoledge/main.py`.
- Start every new router from `user_router()` or `business_router()` in `src/autoledge/api/routers.py`, so it is protected by default. Plain `APIRouter()` is for public health checks only.
- Routes get the database session and the signed-in user or business from `src/autoledge/api/deps.py` (`DbSession`, `CurrentUser`, `CurrentBusiness`, `OwnerBusiness`).
- Auth is a Supabase access token sent as `Authorization: Bearer <token>`, verified against the project's ES256 public keys (no secret is stored).

| Status | When |
| --- | --- |
| 401 | No token, or an invalid, expired or anonymous token, or no profile for the user. The frontend signs the user out |
| 503 | Supabase's key endpoint is unreachable. A server problem, so the user is not signed out |
| 404 | The caller isn't a member of the business in the path, or no such business exists |
| 403 | A member who isn't the owner, on an owner-only route |
| 400 | Plaid Link's public token is invalid or expired: open Link again. Also an invalid list `cursor` |
| 409 | A conflict: the bank is already connected to this business, or a connection belongs to another Plaid environment; a duplicate invoice number, or an invoice change that its matched amount doesn't allow |
| 413 | An uploaded file is larger than 5 MB |
| 422 | The request is invalid: a body or query field, or an uploaded file that isn't an acceptable workbook (the detail says why) |
| 502 | Plaid or Supabase Storage failed or is unreachable. The detail is generic (`"File storage is unavailable"` for Storage); the upstream error is only logged |

Plaid responses never include access tokens, Plaid's own item or account ids, or sync cursors: `id` is always AutoLedge's id.

Two data rules for every route:

1. Ownership ids (`user_id`, `business_id`) come only from the dependencies, never from a request body.
2. Child rows are looked up by both their own id and `business_id`, so an id from another business is a 404.

### Endpoints

Routes return `src/autoledge/schemas/` models, never SQLAlchemy models. Request bodies reject unknown fields with 422. Interactive docs are at `/docs` while the server runs.

| Method | Path | Router | Returns |
| --- | --- | --- | --- |
| GET | `/`, `/health`, `/health/db` | public | Liveness, and database connectivity (503 if the database is down) |
| GET | `/me` | user | The caller's profile: `id`, `email`, `full_name` |
| GET | `/businesses` | user | Only the businesses the caller is a member of, each with `id`, `name`, `currency` and the caller's `role` |
| POST | `/businesses` | user | **201** and the new business. Body: `{"name": "...", "currency": "USD"}` (name trimmed, 1–200 characters; `currency` optional, three uppercase letters, default `CAD`). The creator becomes the owner; the business and the owner membership are created in one transaction |
| GET | `/businesses/{business_id}` | business | That business (`id`, `name`, `currency`) and the caller's `role`. 404 if the caller isn't a member |
| PATCH | `/businesses/{business_id}` | owner | Changes the name, the currency or both, and returns the business. Body: `name` and/or `currency`, same rules as creation; only the fields sent change. A new currency changes display and defaults only: invoices and transactions keep their own, nothing is converted. 422 for an empty body, a `null` value or unknown fields. 403 for members, 404 for non-members |
| POST | `/businesses/{business_id}/plaid/link-token` | owner | A Plaid Link token (`link_token`, `expiration`) for CA and US institutions with 180 days of history. 403 for members, 502 if Plaid fails |
| POST | `/businesses/{business_id}/plaid/items` | owner | **201** and the new connection with its accounts. Body: `{"public_token": "...", "institution_id": "..."}` from Link's `onSuccess` (`institution_id` optional). 400 expired or invalid public token, 403 for members, 409 bank already connected, 502 if Plaid fails. A failure after the exchange removes the item at Plaid again. Then runs the connection's first transaction sync; the connection is kept (still 201) even if that sync fails |
| GET | `/businesses/{business_id}/plaid/items` | business | The business's connections, newest first, each with `status` (`ok` / `needs_attention`) and its accounts |
| POST | `/businesses/{business_id}/plaid/items/{item_id}/sync` | business | Syncs one connection's transactions now (Refresh). **200** with Plaid's `added` / `modified` / `removed` counts, the connection, and `needs_attention`: `{"new", "total"}` confirmed matches needing attention (new = flagged by this sync), or `null` if that count failed (the sync still happened). 404 unknown connection or another business's, 409 a sync is already running / the connection needs to be reconnected / connection from another Plaid environment, 502 if Plaid fails (nothing changes) |
| GET | `/businesses/{business_id}/accounts` | business | Every account of the business, including inactive ones from removed connections (`connected: false`). Connected accounts first, then by name |
| GET | `/businesses/{business_id}/transactions` | business | The business's live transactions (removed ones excluded), newest first (`date`, then `id`). Query: `from` / `to` (inclusive dates; 422 if `from` is after `to`), `account_id`, `pending`, `q` (case-insensitive text in the description or merchant name; `%` and `_` are literal), `limit` (1–200, default 50), `cursor`. Returns `{"items": [...], "next_cursor": ...}`: pass `next_cursor` back as `cursor` for the next page; `null` means the last page (400 for an invalid cursor). `amount` keeps Plaid's sign: **positive = money out** of the account, negative = money in. Each item also has `reconciliation_status` (`unmatched` / `partial` / `matched` / `no_invoice_needed`, `null` while pending), `matched_amount`, `invoices` (its confirmed matches: `match_id`, `invoice_id`, `invoice_number`, `counterparty_name`, `amount`) and `no_invoice_marked_at`. Query `reconciliation` filters by one of those statuses or `pending`; `invoice_id` keeps only the transactions with a **confirmed** match to that invoice (combines with every other filter and the cursor; an unknown invoice, another business's or one with no confirmed match gives an empty page, not a 404) |
| GET | `/businesses/{business_id}/transactions/counts` | business | How many live transactions the list would show under each status tab with the same filters: `{"total", "unmatched", "partial", "matched", "no_invoice_needed", "pending"}`, in one query. Query: the list's filters except the tab, `limit` and `cursor` (`from` / `to`, `account_id`, `q`, `invoice_id`; the same 422s). `total` is every tab together. Used by the status tabs; the reconciliation summary stays whole-business |
| DELETE | `/businesses/{business_id}/plaid/items/{item_id}` | owner | **204**. Removes the connection at Plaid and here; its accounts and transactions stay, marked inactive. 403 for members, 404 unknown connection or another business's, 409 connection from another Plaid environment, 502 if Plaid fails (nothing changes) |
| POST | `/businesses/{business_id}/invoices/parse` | business | Reads an Invoice Template v1 workbook (multipart field `file`) and returns `{"template_version", "fields", "warnings"}`. **Saves nothing.** `fields` holds `direction`, `invoice_number`, `issue_date`, `due_date`, `currency`, `total`, `counterparty_name`, `notes`, each possibly `null`; line items are read to check the total but not returned. 413 over 5 MB, 422 not an acceptable workbook or not the template. See [Invoices and invoice files](#invoices-and-invoice-files) |
| GET | `/businesses/{business_id}/counterparties` | business | Counterparty autocomplete, by name. Query: `q` (1–100 characters; matched ignoring case, accents, punctuation and trailing legal forms such as *Ltd*), `limit` (1–50, default 20), `direction` (`payable` / `receivable`: count only that direction's invoices). Returns `[{"id", "name", "invoice_count"}]`; `invoice_count` is all the counterparty's invoices, or one direction's with `direction`, and can be 0 |
| GET | `/businesses/{business_id}/counterparties/{counterparty_id}` | business | One counterparty: `{"id", "name", "invoice_count"}`, with the same optional `direction`. 404 for an unknown id or another business's |
| POST | `/businesses/{business_id}/invoices` | business | **201** and the invoice. Body: `counterparty_name`, `direction` (`payable` / `receivable`), `invoice_number`, `issue_date`, `due_date` (optional, not before `issue_date`), `currency` (three letters), `total` (above 0, at most 2 decimals), `notes` (optional). The counterparty is found by name the same way as the autocomplete, or created. 409 if the counterparty already has an invoice with this number and direction: `detail` is `{"code": "duplicate_invoice_number", "message": "An invoice with this number already exists for this counterparty and direction", "invoice_id": "<the existing invoice>"}`, or just that message as a string if the existing invoice can't be found (deleted in between) |
| GET | `/businesses/{business_id}/invoices` | business | The business's invoices, newest first (`issue_date`, then `id`). Query: `status`, `direction`, `counterparty_id`, `q` (text in the invoice number or counterparty name; `%` and `_` are literal), `from` / `to` (inclusive issue dates; 422 if `from` is after `to`), `overdue` (due before today and not fully matched), `limit` (1–200, default 50), `cursor`. Returns `{"items": [...], "next_cursor": ...}` like transactions. Each item has `remaining` (total − matched), `overdue` and `has_file` |
| GET | `/businesses/{business_id}/invoices/counts` | business | How many invoices the list would show under each status tab with the same filters: `{"total", "unmatched", "partial", "matched"}`, in one query. Query: the list's filters except `status`, `limit` and `cursor` (`direction`, `counterparty_id`, `q`, `from` / `to`, `overdue`; the same 422s). `total` is every tab together. Used by the status tabs; the reconciliation summary stays whole-business |
| GET | `/businesses/{business_id}/invoices/{invoice_id}` | business | The invoice, with its `file` (`id`, `filename`, `content_type`, `size_bytes`, `uploaded_at`) or `null`, `created_by_name` (the creator's profile name; `null` when unknown, deleted or unnamed) and `matched_transaction_count` (confirmed matches only). The create and edit responses have the same shape; the list has none of these three. 404 unknown invoice or another business's |
| PATCH | `/businesses/{business_id}/invoices/{invoice_id}` | business | Changes only the fields sent (same rules as create); `due_date` and `notes` can be cleared with `null`. 422 empty body, 409 duplicate number (the same `detail` as create), 409 `total` below the matched amount, 409 `direction` or `currency` changed once anything is matched |
| DELETE | `/businesses/{business_id}/invoices/{invoice_id}` | business | **204**. Deletes the invoice and its file; the counterparty stays. 409 if anything is matched |
| POST | `/businesses/{business_id}/invoices/{invoice_id}/file` | business | **201** and the file info. Multipart field `file`: any `.xlsx` workbook (not only the template), checked by content. Replaces an existing file. 413 over 5 MB, 422 not an acceptable workbook, 502 Storage unavailable |
| GET | `/businesses/{business_id}/invoices/{invoice_id}/file` | business | `{"url", "filename", "expires_in": 60}`: a signed download link valid for 60 seconds, made on each request. 404 no file, 502 Storage unavailable |
| DELETE | `/businesses/{business_id}/invoices/{invoice_id}/file` | business | **204**. Removes the file; the invoice stays. 404 no file |
| GET | `/businesses/{business_id}/reconciliation/summary` | business | Invoice counts (`total`, `unmatched`, `partial`, `matched`, `overdue`, `payable`, `receivable`), live transaction counts by reconciliation status and `pending`, `open_suggestions`, `needs_attention`, and per currency `payables_outstanding`, `receivables_outstanding`, `unmatched_money_out`, `unmatched_money_in`. See [Reconciliation](#reconciliation) |
| GET | `/businesses/{business_id}/reconciliation/suggestions` | business | Suggested invoice and transaction pairs, best first: `{"items": [{"invoice", "transaction", "amount", "score", "reasons"}], "next_cursor"}`. Query: `limit` (1–100, default 25), `cursor` (400 if invalid). Each invoice and transaction appears at most once |
| GET | `/businesses/{business_id}/invoices/{invoice_id}/candidates` | business | Up to 50 transactions this invoice could be matched to by hand, best first, whatever their score, plus those already decided about: `{"items": [{"transaction", "score", "reasons", "suggested_amount", "existing_match"}]}`. 404 unknown invoice or another business's |
| GET | `/businesses/{business_id}/transactions/{transaction_id}/candidates` | business | The same from the transaction's side (`invoice` instead of `transaction`). 404 unknown, removed or another business's transaction |
| POST | `/businesses/{business_id}/reconciliation/matches` | business | **201** and the decision. Body: `invoice_id`, `transaction_id`, `decision` (`confirmed` / `rejected`), `amount` (confirmed only; default: as much as both have left; above 0, at most 2 decimals), `source` (`suggested` / `manual`). The server computes `score` and `reasons`. 404 unknown invoice or transaction, 422 not matchable (pending, removed, no currency, other currency, wrong direction) or a bad amount, 409 marked *No invoice needed*, the pair already has a decision, or the amount is more than what is left on either side |
| DELETE | `/businesses/{business_id}/reconciliation/matches/{match_id}` | business | **204**. Unmatch: deletes a decision (confirmed or rejected) and recomputes the invoice's matched amount. Works when the bank removed the transaction. 404 unknown match or another business's |
| POST | `/businesses/{business_id}/transactions/{transaction_id}/no-invoice` | business | **200** and the transaction. Marks it *No invoice needed* (idempotent). 404 unknown, removed or another business's, 422 pending, 409 it has a confirmed match |
| DELETE | `/businesses/{business_id}/transactions/{transaction_id}/no-invoice` | business | **200** and the transaction. Clears the mark (idempotent). 404 unknown, removed or another business's |
| GET | `/businesses/{business_id}/reconciliation/needs-attention` | business | Confirmed matches whose transaction the bank removed or changed since: `{"items": [{"match_id", "amount", "decided_at", "reasons", "invoice", "transaction"}], "total"}`, newest decision first |

## Plaid (Sandbox)

Bank connections go through [Plaid](https://plaid.com/docs/). All Plaid calls live in `src/autoledge/services/plaid.py`; routes never touch the SDK or access tokens directly.

- **Keys:** put `PLAID_CLIENT_ID` and the **Sandbox** `PLAID_SECRET` from the Plaid Dashboard's Keys page in `.env.development` (see [Environment variables](#environment-variables)).
- **Sandbox only in development.** The Plaid environment follows `ENVIRONMENT`: Sandbox unless it is `production`. Every stored connection records its environment, and a token from another environment is refused (409).
- **Test logins** in Plaid Link: `user_good` / `pass_good` (for example with *First Platypus Bank*, a non-OAuth institution). Use `user_small_business` for demo data.
- **Refresh** is `POST …/plaid/items/{item_id}/sync`. Without webhooks it is also how local data stays current.
- **Right after connecting**, Plaid may not have transactions ready yet (the first sync then brings nothing). Refresh again after a few seconds; the first Refreshes also bring the rest of the history, reported as `modified`.
- With the Sandbox user `user_transactions_dynamic`, Plaid's `/sandbox/transactions/refresh` creates new activity (new transactions, pending ones posting) to sync.
- **Webhooks stay off day to day:** leave `PLAID_WEBHOOK_URL` unset. Testing webhooks through a tunnel is covered in N16.
- Access tokens are stored only encrypted (`PLAID_TOKEN_ENCRYPTION_KEY`) and never returned or logged.

## Invoices and invoice files

Invoices are recorded by hand or read from **Invoice Template v1** (`AL-INV-1`). Any member of a business can do everything here. An invoice with a confirmed match (see [Reconciliation](#reconciliation)) can't be deleted, its total can't go below the matched amount, and its direction and currency are locked. Rejected matches don't count.

### Importing from the template

1. The browser sends the workbook to `POST …/invoices/parse`, which saves nothing.
2. A person reviews the returned fields and fixes what the warnings point at.
3. The browser creates the invoice with `POST …/invoices`.
4. It uploads the same file again to `POST …/invoices/{invoice_id}/file`.

The parser (`src/autoledge/services/invoice_parser.py`) refuses with **422** what can't be read safely:

| Detail | Why |
| --- | --- |
| *Not a valid .xlsx file* | Not a zip workbook (the type is checked by content, never by the name or the type the client sent) |
| *Macro-enabled workbooks aren't accepted* | It contains macros |
| *Workbooks with links to other files aren't accepted* | It has external links |
| *This workbook is larger than the template allows* | Too many zip members, sheets, rows or columns, or a zip bomb |
| *This isn't the AutoLedge invoice template (no 'Invoice' sheet)* / *Unknown template version …* | Parse only: not template v1 |

Everything a person can fix is a **warning** instead: `{"code", "message", "field", "row"}`, where `field` names the field in `fields` and `row` the worksheet row for line warnings.

| Code | Meaning |
| --- | --- |
| `required_missing` | A required field is empty |
| `direction_invalid` | The direction isn't *Payable* or *Receivable* |
| `date_invalid` | A date can't be read |
| `due_before_issue` | The due date is before the issue date |
| `currency_invalid` | Not a three-letter currency code |
| `total_mismatch` | The total in the file differs from its lines by more than 0.01; the file's total is used |
| `total_not_positive` | The total is 0 or less |
| `line_incomplete` | A line has a description but no quantity, unit price or tax |
| `tax2_missing_rate` | A second tax is named without a rate |
| `lines_after_blank` | Lines continue after a blank description; they are ignored |

### Invoice files

- **Bucket:** the private Storage bucket `invoice-files`, created by an Alembic migration (5 MB limit, `.xlsx` only). There are no Storage policies: only the backend reaches it, with the secret key.
- **One file per invoice**, at most **5 MB**. Uploading again replaces it.
- **Path:** `{business_id}/{invoice_id}/{file_id}`, ids only, never the uploaded file name. The name is kept for display and as the download name, with folders and control characters removed.
- **Downloads** are signed URLs valid for **60 seconds**, made after the membership check on each request. A signed URL is a credential: it is never stored or logged.
- **Order of work:** an upload writes the object first and then the row (the object is deleted again if the row fails); a delete removes the row first and then the object.
- **A leftover object** is one whose row is already gone because deleting it from Storage failed. The request still succeeds, and the warning `Leftover invoice file object: invoice …, file …` is logged with ids only. Such an object is never served (no row points to it) and can be removed from the bucket by hand.

**The secret key.** Create it in the Supabase dashboard under **Project Settings → API Keys → Secret keys** (`sb_secret_…`; a legacy `service_role` key also works) and put it in `SUPABASE_SECRET_KEY` in `.env.development` or the production environment. It bypasses row-level security, so it stays on the backend: **never a `VITE_` variable**, never in the frontend, and only `src/autoledge/services/storage.py` sends it, only to Storage.

## Reconciliation

AutoLedge suggests which bank transaction paid which invoice; a member confirms or rejects. Any member of a business can do everything here. The rules live in `src/autoledge/services/reconciliation.py` (pure, no database) and the database half in `services/reconciliation_store.py`.

- **Sign rule.** A **payable** invoice is paid by money out (Plaid `amount > 0`), a **receivable** invoice by money in (`amount < 0`). An amount of 0 fits neither.
- **What can be matched.** Same business and same currency; the sign fits the direction; the transaction is posted (not pending), live (not removed), has a currency and isn't marked *No invoice needed*.
- **Allocation.** A confirmed match allocates an amount of the transaction to the invoice; one transaction can pay several invoices and several transactions one invoice. What is confirmed never exceeds the invoice's `total` nor the transaction's `abs(amount)`. Each decision locks the invoice row and then the transaction row (`FOR UPDATE`, always in that order) and checks against the confirmed sums read after the locks, so two racing requests can't over-allocate. `invoices.amount_matched` is then recomputed as the sum of the invoice's confirmed matches, never incremented. A short-paid invoice (a bank fee, say) stays `partial`: there is no write-off.
- **Suggestions are computed when asked, never stored.** Only decisions (`confirmed`, `rejected`) are stored, so a suggestion can't go stale and a rejection keeps the pair out of the list. Scoring, out of 100: 60 when the amounts left on both sides are exactly equal; 25 when the transaction date is between the issue date and 14 days after the due date (45 days after issue when there's no due date), or 10 when it is up to 7 days before or 14 days after that window; 15 when every word of the counterparty's name is in the merchant name or description, or 7 when some are. A pair is suggested from 70 points; each invoice and transaction appears once, the best pairs taken first and ties going to the transaction closest to the due date. The whole list is recomputed on each request (three queries): fine at one small business's scale. Candidate lists (for matching by hand) aren't limited by score.
- **No invoice needed.** A posted transaction that never has an invoice (a bank fee, a transfer) can be marked; it then can't be matched. Marking is refused while it has a confirmed match; the mark can be cleared.
- **Needs attention.** A confirmed match whose transaction changed after it was confirmed: `transaction_removed`, `amount_changed` (now less than what is allocated to it), `currency_changed`, `direction_changed` or `now_pending`. It is computed when asked, never stored, so it is only as fresh as the last Refresh (webhooks, N16, would make it timely). The manual sync reports how many matches it newly flagged. The only fix is to unmatch (`DELETE …/reconciliation/matches/{id}`) and match again.
- **The summary's amounts** leave out pending, marked and currency-less transactions: they can't be matched, so they aren't open.

### Seed invoices (development only)

To try reconciliation with the Sandbox's `user_small_business` data, which has invented merchants and no invoices:

```powershell
uv run seed-invoices <business_id>            # create
uv run seed-invoices <business_id> --remove   # delete them again
```

- **It writes to the database `.env.development` points at: the shared dev database.** It refuses to run unless `ENVIRONMENT` is `development`, and refuses a business id that doesn't exist.
- From the business's posted, live transactions with a currency it creates up to 12 payable and 6 receivable invoices with the exact amounts and currencies, two same-amount recurring bills and four invoices nothing pays (one overdue). Numbers start with `SEED-`. It never creates matches and uploads nothing.
- For each invoice it writes an Invoice Template v1 workbook to `backend/seed_output/` (ignored by git; `--out <folder>` to change it), which the parser reads back with no warnings.
- Running it again skips what exists. `--remove` keeps invoices with a confirmed match or a file: unmatch first.
- It prints counts only.

## Cash forecast

`GET /businesses/{business_id}/forecast?period=30|60|90` returns the projected cash balance for every day from today to the end of the period, the end-of-period figure (also saved in `baseline_forecasts`) and the `method` used. The Overview page draws the daily path in its Cash flow card.

- **Inputs.** The business's active depository accounts: their current balances, and up to 365 days of live transactions (pending included, internal transfers between those accounts excluded). The same freshness and history checks as before apply (balances and sync under 48 hours old, completed history sync, one currency, at least one transaction). Days before the first transaction, up to 90 days back, count as quiet days.
- **Model (`method: "lightgbm"`, the default).** `src/autoledge/forecasting/cash_path.py` and the model file next to it (`cash_path_lgbm_v2.txt.gz`). One LightGBM model predicts the change in balance 1, 2, 3, 5, 7, 10, 14, 21, 30, 45, 60, 75 and 90 days ahead; the days in between are interpolated. Its inputs are built from the daily money in and out: balance against its 30- and 90-day average, minimum and maximum, net flows over 7 to 365 days, volatility, the same window one to three months earlier, day of month and month. Money values are divided by the business's average daily cash movement, so one model serves businesses of any size. It needs at least 60 days of history (the 90-day check above guarantees that).
- **Straight line (`method: "straight_line"`).** The original v1 projection (today's balance plus the 90-day average daily net flow times the day) is kept as `BaselineForecastGenerator` and can be passed to `CashFlowForecastService` explicitly.
- **How the model was chosen.** Chronological backtests on the public Berka (PKDD'99) bank dataset (4,500 accounts) and on a real small business's Chapter 11 monthly operating reports. The model beat a flat-balance forecast, the straight line and five pretrained time-series models (Chronos-2, Chronos-Bolt, TimesFM 2.5, TimesFM 3.0, Moirai 2.0). Public small-business transaction data is very scarce, so it should be retrained and re-validated on AutoLedge's own data as businesses connect.

## Code quality

[Ruff](https://docs.astral.sh/ruff/) lints and formats the code. Its settings are in `pyproject.toml`. Run these before every commit (the tests need the local test database running; see [Testing](#testing)):

```powershell
uv run ruff check .
uv run ruff format .
uv run pytest -q
```

`ruff check --fix .` fixes what it safely can (for example import order). Migrations in `alembic/versions/` are excluded on purpose.

## Testing

The tests run with [pytest](https://docs.pytest.org/) against a throwaway local Supabase stack in Docker: a real PostgreSQL with Supabase's `auth` schema, on `127.0.0.1:54322`. They never touch the shared dev database or its Storage, never call Plaid and don't need any `.env` file.

### One-time setup

1. Install **Docker Desktop** and start it (the WSL 2 backend is fine). `docker info` must print server details without an error.
2. Install the **Supabase CLI** with Scoop (or prefix every `supabase` command below with `npx`):

   ```powershell
   scoop bucket add supabase https://github.com/supabase/scoop-bucket.git
   scoop install supabase
   supabase --version
   ```

3. Make sure **ports 54321 to 54324** are free. This prints nothing when they are:

   ```powershell
   Get-NetTCPConnection -LocalPort 54321,54322,54323,54324 -ErrorAction SilentlyContinue
   ```

No Supabase account or login is needed: the local stack is offline and uses throwaway keys.

### Running

From `backend/`:

```powershell
supabase start      # the first time downloads images and takes a few minutes; then seconds
uv run pytest -q
supabase stop       # when you're done
```

The stack can stay running between test runs; the tests need it to be up. The sync and reconciliation engine tests need no database:

```powershell
uv run pytest -q tests/test_plaid_sync.py tests/test_reconciliation_engine.py
```

### How it works

- **The schema comes from Alembic.** At the start of every test session, `alembic upgrade head` builds the schema on the local database (from empty the first time), so a new migration is picked up automatically. `tests/test_migrations.py` also runs `alembic check` to prove the models match the migrations.
- **Each database test is rolled back.** The `db_session` fixture runs the test inside a transaction that is always rolled back; a route's own `db.commit()` only releases a savepoint. Tests don't see each other's rows.
- **`committed` is for locks and races.** Its sessions really commit, so two of them can contend for a row lock. Everything in the app tables and `auth.users` is wiped afterwards.
- **The migration chain round trip** (`downgrade base`, then `upgrade head`) drops every table, so it is excluded from the normal run, together with data-migration tests that step one revision down and back up (the business currency backfill). Run them with:

  ```powershell
  uv run pytest -m migration_chain -q
  ```

### Safety

- `tests/conftest.py` sets every setting itself before the app is imported, with dummy or local values. Real environment variables beat `.env` files, so `.env.development` is never read.
- A guard refuses any database other than `127.0.0.1:54322` (or `localhost:54322`) before connecting, truncating or running Alembic.
- `services.plaid.client()` is replaced for every test with one that fails, so no test can reach Plaid.
- Storage calls fail the same way unless a test asks for `fake_storage` (in memory) or `local_storage` (the local stack's bucket, read with the key `supabase status` gives; every object it creates is deleted afterwards).
- Tokens are signed with a throwaway key generated per test session; Supabase's key set is never fetched.

### The schema comes only from Alembic

`backend/supabase/` holds only the local stack's configuration (`config.jsonc`). Never add files to `supabase/migrations`, and never run `supabase db reset`, `supabase db push`, `supabase link` or `supabase login` for this project.

### Writing tests

Every story ships its own tests. Use the shared pieces in `tests/`:

| Piece | Where | What it gives you |
| --- | --- | --- |
| `client` | `conftest.py` | The real app, on the rolled-back session, accepting test tokens |
| `db_session` | `conftest.py` | A session rolled back after the test |
| `headers_for(user, **claims)` | `conftest.py` | An `Authorization` header for a user; claims override `aud`, `iss`, `exp_in`, `alg` and so on |
| `fake_jwks` | `conftest.py` | The test key set; set `.down = True` to simulate Supabase's key endpoint being unreachable |
| `committed` | `conftest.py` | A factory of sessions that really commit, wiped afterwards |
| `make_user`, `make_business`, `add_member` | `factories.py` | Rows through the given session (`make_user` goes through `auth.users` and the sign-up trigger) |
| `make_counterparty`, `make_invoice`, `make_invoice_file` | `factories.py` | Invoice rows; `make_invoice(..., amount_matched=...)` sets a matched amount directly |
| `make_plaid_item`, `make_financial_account`, `make_transaction`, `make_match` | `factories.py` | Bank rows and reconciliation decisions. `make_transaction` defaults to 100.00 CAD money out, posted and live; `make_match` does **not** update the invoice's `amount_matched` |
| `fake_storage` | `conftest.py` | An in-memory Storage the routes use; its `objects` and `deleted` show what happened, and `.failing = {"upload", "delete", "sign"}` simulates an outage |
| `local_storage` | `conftest.py` | The real `invoice-files` bucket on the local stack, cleaned up afterwards |
| `template_bytes()`, `workbook_bytes(mutate)`, `rezip(...)` | `workbooks.py` | The template fixture `tests/fixtures/invoice_template_v1.xlsx` as bytes; a copy changed through openpyxl (named cells via `set_cell`, `set_line`, `clear_lines`); a copy with zip members added, replaced or dropped |

Conventions:

- Test money rules with `Decimal` values, never floats, and test them at the service layer as well as through the API.
- A test of row locks or two requests racing uses `committed`, not `db_session`.
- Workbook tests start from the template fixture and change it in code (`workbook_bytes`, `rezip`) rather than adding more `.xlsx` files. openpyxl drops cached formula values when it saves, so a changed copy exercises the parser's recomputation.
- A database rule that must fail is run inside `db_session.begin_nested()` under `pytest.raises(IntegrityError)`, so the session stays usable, and the test checks the constraint's name in the error.

### Troubleshooting

| Problem | Fix |
| --- | --- |
| *Test database not reachable on 127.0.0.1:54322* | Start Docker Desktop, then `supabase start` from `backend/` |
| `supabase start` reports a port in use | Free the port, or stop the other Supabase stack using it (`supabase stop` in that project) |
| *Refusing to run tests against …* | The test database URL in `tests/support.py` or `tests/conftest.py` was changed; the tests only run against the local test database |

## Database migrations

The database schema is managed with [Alembic](https://alembic.sqlalchemy.org/). Migrations live in `alembic/versions/` and are the only way the schema changes: never edit tables in the Supabase dashboard. Run every command from the `backend` directory.

Alembic reads the development settings by default. To migrate production, run `$env:APP_ENV = "production"; uv run alembic upgrade head` in a terminal with production values, then `Remove-Item Env:APP_ENV`.

### Team rules

1. **After every pull, apply migrations** before running the server:

   ```powershell
   uv run alembic upgrade head
   ```

2. **One migration per pull request.** If a PR changes models, it includes exactly one new migration for those changes.
3. **Never edit a migration that has been merged** to `main`. To fix or undo it, write a new migration.
4. **Read every autogenerated migration before applying it.** Autogenerate is a draft, not a final answer (see below).
5. **Every migration must downgrade.** Hand-written SQL (functions, triggers) needs a matching `downgrade()` that removes it.

### Common commands

| Task | Command |
| --- | --- |
| Apply all pending migrations | `uv run alembic upgrade head` |
| Show the database's current revision | `uv run alembic current` |
| Show the migration history | `uv run alembic history` |
| Create a migration from model changes | `uv run alembic revision --autogenerate -m "short description"` |
| Undo the most recent migration | `uv run alembic downgrade -1` |

### Making a schema change

1. Change or add the model in `src/autoledge/models/`. New model modules must be imported in `models/__init__.py`, or Alembic won't see them.
2. Generate the migration:

   ```powershell
   uv run alembic revision --autogenerate -m "add invoices"
   ```

3. Open the new file in `alembic/versions/` and check it:
   - A renamed column or table shows up as a **drop plus an add**, which deletes data. Replace it with `op.alter_column(..., new_column_name=...)` or `op.rename_table(...)`.
   - A new `NOT NULL` column on a table that already has rows needs a `server_default`.
   - Partial unique indexes and check constraints sometimes need hand edits.
4. Apply it, then check that it reverses cleanly:

   ```powershell
   uv run alembic upgrade head
   uv run alembic downgrade -1
   uv run alembic upgrade head
   ```

5. Commit the model change and the migration together.

### When two branches both add a migration

If both developers add a migration from the same starting point, Alembic ends up with two heads and `upgrade head` fails with a "multiple heads" error. Whoever merges second fixes it: rebase on `main`, then change the `down_revision` in your own migration file to the revision id of the migration that was merged first. Check with:

```powershell
uv run alembic heads
```

It should list exactly one revision.
