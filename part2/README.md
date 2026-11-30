# Peakfuel Part 2

Peakfuel is a local competitive-search pipeline for the QuickShelf mock. It
crawls store and keyword results, stores the source evidence and normalized
placements in SQLite, computes trust-aware metrics, and serves a FastAPI
dashboard API with a React morning view and an auditable ask-box.

Part 2 is independent of the Zepto work in `part1/`. It does not import Part 1
code or data.

## Status

The crawler, SQLite layer, quality checks, analytics, API, ask-box contract and
frontend are implemented. The full crawl finished after a forced interruption
and restart against the same database. Its final statuses, the deterministic
mock patterns and the browser workflow are recorded in
`ACCEPTANCE-QUESTIONS.md`. Do not start a second crawler against the same
database.

Live OpenAI and Anthropic calls are testable when a provider key is set in the
environment. The ask-box was verified with the Anthropic API and the mock
server on 2026-11-30. Provider boundaries, API behavior and numerical rendering
are deterministically tested.

## Local setup

Use Windows PowerShell. Run one command group per terminal and keep the mock,
API, frontend and crawler in separate terminals.

From the repository root, install the Python environment:

```powershell
Set-Location .\part2
uv sync --locked --python 3.11
```

Start the unchanged QuickShelf mock from the repository root in a second
terminal:

```powershell
Set-Location "C:\dev\Netr - Take-home (2)"
python .\relevant-docs\quickshelf_mock.py
```

Create the ignored runtime directory before the first crawl. `New-Item -Force`
is safe to repeat:

```powershell
Set-Location "C:\dev\Netr - Take-home (2)"
New-Item -ItemType Directory -Force .\part2\data | Out-Null
```

The default `part2/data/` directory is ignored by Git. A fresh clone does not
contain it, so create it before using the example database path.

Run a crawl from `part2/`:

```powershell
Set-Location .\part2
uv run peakfuel crawl `
  --db .\data\peakfuel.sqlite3 `
  --base-url http://127.0.0.1:8765 `
  --start 2026-11-01 `
  --end 2026-11-14
```

The CLI defaults to 10 request starts per second and concurrency 4. Use
`--rate` and `--concurrency` to change those bounds. `peakfuel status --db
<path>` prints coverage, page states, attempts and placements. Repeat the same
crawl command with the same database to resume. The database owns a fixed
catalog and date scope, so use a new database for a new source or scope.

Run one crawler process per database. A graceful Ctrl+C prints progress and
exits 130. A forced termination leaves accepted pages and raw attempts for the
next run; unfinished work is returned to `pending` during resume. The crawler
uses one sequential worker per canonical store, a global request pacer and a
global Retry-After cooldown. It has bounded retries and no repair pass or
parallel crawler mode.

## API and dashboard

Start the API in a new terminal after a database has been initialized:

```powershell
Set-Location .\part2
$env:PEAKFUEL_DB = (Resolve-Path .\data\peakfuel.sqlite3).Path
uv run uvicorn peakfuel.api:app --host 127.0.0.1 --port 8000
```

The API exposes exactly `/health`, `/api/dashboard`, `/api/evidence` and
`/api/ask`. `PEAKFUEL_DB` selects the read-only SQLite dataset. If it is not
set, the API falls back to `peakfuel.sqlite3` in its process working directory.

The frontend uses the Vite proxy configured for `127.0.0.1:8000` and runs in a
fourth terminal:

```powershell
Set-Location .\part2\frontend
npm ci
npm run dev
```

Open `http://127.0.0.1:5173`. The frontend reads no provider secrets. A
collapsible sidebar switches between five pages, each with its own URL hash:

- **Today** (`#/today`): headline change, organic and sponsored KPIs with
  sparklines, and four "check this morning" cards for losses, competitor gains,
  latest-day stockouts and data quality.
- **Visibility** (`#/visibility`): presence or slot-share trend charts per
  channel, the endpoint comparison and a day-by-day table.
- **Shelf moves** (`#/moves`): Peakfuel losses by channel and competitor
  slot-share changes.
- **Stock** (`#/stock`): state counts, a store-by-day stockout heatmap that
  filters the product table, and paged product-day states.
- **Data trust** (`#/trust`): cell states by day, state definitions, source
  queries and metric formulas.

The scope bar (date presets, city, stores, keywords, depth) applies to every
page. The Ask panel opens from the sidebar or with `/` on any page and docks
beside the report on wide screens. Organic and sponsored stay separate, trend
gaps stay gaps, partial and unknown states keep their labels, and every
Evidence button opens the exact SQL, parameters and rows behind a number.

## Ask-box configuration

Copy `part2/.env.example` as a reference and set variables in the API terminal
or in the process environment. The API does not load dotenv files.

The server accepts `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`. Set
`PEAKFUEL_MODEL` to an explicit model supported by the selected provider. When
both provider keys exist, also set `PEAKFUEL_PROVIDER` to `openai` or
`anthropic`; the application does not choose a provider in that case. With one
key, the corresponding provider can be inferred, but the model is always
required. There is no default model or silent fallback.

The provider only interprets the question into a validated semantic intent. It
does not receive metrics, raw response bodies, arbitrary SQL or tool access.
The server validates the returned intent, applies the existing analytics
formulas, executes approved parameterized SQL and renders numerical prose from
the resulting values. Each answered response carries its effective scope,
coverage, formulas, SQL parameters and source-attempt references. A provider
refusal becomes a clarification; malformed, truncated or failed provider
responses do not become numerical answers.

## Trust and metric rules

Every canonical store, keyword and day cell exists in the database before page
acquisition and starts as `missing`. Missing data never becomes zero. The
coverage states are:

| State | Meaning |
|---|---|
| `missing` | No accepted page 1 evidence exists. |
| `partial` | Page 1 is accepted, but required later pages are not. |
| `complete` | All required pages are accepted with matching totals. |
| `soft_fail_resolved` | A malformed empty recovered on a bounded retry. |
| `genuine_empty` | A validated response contains `total: 0`. |

An empty 200 response without `total` is malformed, even after all retries. It
does not become `genuine_empty`. A valid empty needs no confirmation requests.
Page 1 grants first-screen eligibility; full pagination grants full-search
eligibility. A partial cell can support first-screen metrics while remaining
excluded from full-search metrics. Stock observations retain their accepted
page and position provenance, including observations outside the first screen.

Visibility uses separate organic and sponsored channels. Weighted aggregates
use `monthly_searches` from the catalog. Slot share and presence return their
numerators and denominators. A measured empty has zero presence and an
undefined slot share because its channel denominator is zero. A missing cell
contributes neither numerator nor denominator.

Daily trends retain null gaps. Comparisons use matched eligible endpoint
cohorts at the selected start and end dates. They describe observed endpoint
changes, not weekly averages, onset or cause. Losses and competitor movement
retain the relevant endpoint attempt IDs. Stock reports `in_stock`,
`out_of_stock`, `conflict` or `unknown`; an unknown observation does not mean
out of stock.

## Evidence and storage

Each request records its endpoint, cell/page, start and finish times, HTTP
status, outcome, error category and Retry-After. Accepted pages link to the
accepted attempt and retain the exact response bytes in SQLite. A failed
normalization transaction rolls back normalized rows while preserving the raw
attempt for replay. Resume can replay a received final attempt without another
network request and without resetting the three-attempt budget.

The implementation first measured valid source envelopes before choosing a raw
body format. The 42-response sample had a 1,181.9524-byte mean and a 1,497-byte
maximum. At 5,544 requests, raw bodies project to about 6.6 MB at the measured
mean and about 25 MB for three attempts at the sampled maximum. SQLite BLOBs
fit this bounded local source and keep attempt links portable, so the pipeline
does not maintain a second digest-addressed file store.

The ask-box and evidence drawer expose SQL and normalized rows, while raw body
bytes remain local to the SQLite database and are auditable through attempt IDs.
The API never returns raw body bytes.

## Verification

Python checks from `part2/`:

```powershell
uv sync --locked --python 3.11
uv run pytest -q
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy src
```

The latest recorded full Python gate passed 129 tests, Ruff lint and format
checks, and strict mypy. It also checked the locked dependency set. The focused
source-slice check against the unchanged mock recorded five complete cells and
one genuine empty, 12 accepted pages, 72 placements and 15,422 raw bytes. That
small run did not estimate full-crawl reliability.

Frontend checks from `part2/frontend/`:

```powershell
npm ci
npm test
npm run typecheck
npm run lint
npm run build
```

The recorded frontend gate passed 23 tests (15 component, 8 helper), typecheck,
lint and the Vite build. With the API and Vite running, the browser check from
`part2/` drives the real UI:

```powershell
python scripts/browser_acceptance.py --check-unavailable --screenshots-dir data/ui
```

## Review corrections

The implementation incorporates review findings that affected trust or
recoverability. Initial schema thinking considered raw files, then changed to
SQLite BLOBs after measuring real response sizes. Malformed empty responses are
kept unmeasured instead of being promoted to genuine empties. A saved final
attempt response now survives restart and replays through production
validation. Nonempty-to-empty endpoint losses remain visible even when the
current share has a zero denominator.

The API now rejects silent duplicate scalar filters, requires explicit provider
selection when both keys are present, validates provider envelopes before use,
and maps Anthropic refusals to clarification. The frontend keeps saved scope
visible after failed refreshes, blocks Ask during mixed-scope refreshes,
distinguishes `unmeasured` from `undefined`, and exposes evidence with the
source scope frozen. These are implementation findings from actual review and
regression tests, not personal disagreement claims.

## Approach and Findings

The pipeline separates intent parsing from execution. The ask-box accepts a natural
language question, routes it to a provider (Anthropic or OpenAI) to parse semantic
intent, validates the returned intent against a fixed allowlist, executes approved
deterministic SQL against aggregated analytics views, and renders numerical results
with source evidence. This design ensures that every number in every answer is
auditable: the SQL is shown, the parameters are shown, and the matched rows are
shown. No LLM receives metrics, raw response bodies, or arbitrary SQL; refusals and
malformed responses surface as clarifications, never as answers.

Storage uses SQLite with raw response bytes retained as BLOBs for audit. Measured
real response sizes (42 samples, 1,181 byte mean, 1,497 max) project to ~6.6 MB
at full crawl scale. BLOBs keep attempt links portable and simplify resume; the
pipeline does not maintain a separate digest-addressed file store.

Coverage semantics separate first-screen (page 1 only) from full-search (all pages)
eligibility. A partial cell with page 1 but no later pages feeds first-screen metrics
while excluded from full-search aggregates. This matches the Nov 9 partial 502 outage
pattern exactly and keeps the trust model coherent: missing data never shows as zero,
partial data shows with an asterisk, and unknown observations don't become false facts.

## Scale and deferred work

The current design targets one host and one crawler process. At 40 stores by
150 keywords across four runs per day, the expected shape is 24,000 cells and
up to 72,000 page requests per day. A deployment would need scheduled runs,
shared rate coordination, retention and backups, observability for missing and
partial weighted coverage, and a recovery policy. Postgres is the later storage
option once write volume and query latency justify the migration. Distributed
queues, leases, repair commands, revision hashes, dataset hashes and
materialized metrics are outside this take-home.
