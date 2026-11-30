# Task 1: Peakfuel acquisition, persistence, quality and analytics

Implemented in place on `feat/part2-peakfuel`, 2026-11-30. Scope follows Task 1
of the approved plan. API, ask-box and frontend remain for later tasks. Changes
stay under `part2/`; no commits, agents, worktrees, credentials or root-document
edits form part of this work.

## Run

Python 3.11+ and uv are required. From `part2/`:

```powershell
uv sync --python 3.11
# In another terminal, from the repository root:
python relevant-docs/quickshelf_mock.py
# From part2/:
uv run peakfuel crawl --db peakfuel.sqlite3 --base-url http://127.0.0.1:8765 --start 2026-11-01 --end 2026-11-14
uv run peakfuel status --db peakfuel.sqlite3
```

Optional `--rate` defaults to 10 starts/second; `--concurrency` defaults to four.
`uv run python -m peakfuel` exposes the same CLI. Repeat the crawl command with
the same DB, dates and base URL to resume. Parent directories must exist. A new
scope or source requires a new database. `status` reports coverage, page states,
attempt count and placement count. Completion means the finite crawl finished;
the status summary, rather than the process exit code, says how much succeeded.
Ctrl+C prints progress and exits 130. A forced process kill requires no cleanup
before restart. Run one crawler process per database.

## Package and public interfaces

- `peakfuel.db.connect(path)` creates the schema and returns a stdlib SQLite
  connection with foreign keys and WAL enabled. The caller owns its lifetime.
- `db.initialize(connection, stores, keywords, start, end, base_url)` validates
  catalogs and creates the complete expected cell grid in one transaction.
- `await Crawler(connection, base_url, rate=10, concurrency=4).run(start, end)`
  fetches catalogs for a new DB and resumes page work. An initialized DB also
  supports `run()` without dates. The returned dictionary matches `db.status`.
- `quality.validate_page(body, store, keyword, day, page)` returns a validated
  Pydantic v2 `Page`, or raises `ValueError`/`ValidationError`.
- `Scope(start, end, city=None, stores=(), keywords=(), depth="first_screen")`
  is a frozen dataclass. Dates are inclusive. Filters intersect. S07 filters
  resolve to S03. `depth` also accepts `full_search`.
- `Analytics(connection_or_path).dashboard(scope)` returns plain dictionaries:
  `scope`, `coverage`, `visibility`, `daily_trend`, `comparison`, `losses`,
  `stock`, `competitor_movement` and `evidence`.
- `Analytics(...).evidence(scope)` returns three parameterized SQL records,
  each containing `id`, `sql`, `params` and result `rows`. Call `close()` when
  Analytics opened its own read-only path connection; caller connections stay
  open. Task 2 can wrap these interfaces without owning metric formulas.

## Persistence and recovery

The schema contains metadata, stores, keywords, cells, pages, attempts and
placements. Catalog metadata retains S07 with `canonical_id=S03`; acquisition
creates cells only for canonical stores. The actual source catalog fixture
produces 12 catalog entries and 1,848 expected cells for November 1–14. Every
cell starts as `missing`, before any search request. Page 1 starts pending;
accepted pagination creates the next required page, up to page 3.

Each request first commits an attempt with its endpoint, cell/page and start
time. Its response commits status, exact HTTPX response content bytes, finish
time, error category and parsed Retry-After. Transport failures and interruption
have no response body. No log contains full response bodies or credentials.
Catalog attempts use null cell/page and retain their bodies too.

Acceptance commits the page, its attempt link, every placement, the next page
and cell eligibility together. `(cell_id, position)` and `(cell_id, page)` are
unique. Cross-page totals must agree. The accepted attempt must belong to that
cell/page and have HTTP 200 and a received outcome. Failure during insertion
rolls the normalization transaction back while preserving the raw attempt.

On restart, unfinished attempts become `interrupted`; running pages become
pending. Accepted and exhausted pages stay terminal. All started attempts count
toward the same three-attempt page budget, including interrupted requests.
Exhaustion therefore survives restarts. Before checking network budget, pending
pages replay saved HTTP 200 attempts whose outcome is still `received` through
the same production validation and atomic acceptance path as fresh responses.
Replay preserves the original attempt ID and uses no additional network attempt,
including when the saved response is the third attempt. Invalid saved bodies
become rejected attempts with a concrete validation reason; they do not reset
the budget. A normalization transaction failure leaves the received body available
for replay on the next restart.
Cached catalog responses undergo validation again before reuse. Metadata binds
the database to the source before catalog requests; a resume cannot mix sources.

The crawler keeps one sequential worker per canonical store and a global
request semaphore. This gives S10 at most one active request, with a ten-second
HTTPX timeout; other requests use five seconds. A shared pacer spaces request
starts, including catalog calls and retries. HTTP 429 extends a global cooldown;
the longest deadline wins. The deadline also persists as epoch time for restart.
Already dispatched requests can finish during cooldown. Numeric and HTTP-date
Retry-After values work; invalid values use one second. Retries after 429 wait
for the header deadline and normal pacing, without an extra backoff. Other
transient failures use one- and two-second backoff, within three attempts.

HTTP 408, 429, 5xx and transport failures are retryable. Other non-200 statuses
stop that page as permanent failures. Malformed/invalid responses have a bounded
retry budget. Exhausted pages carry a reason, such as
`transient_exhausted:http_502`, `transient_exhausted:soft_empty`, or
`permanent:http_400`. Catalog exhaustion stops acquisition with an error rather
than inventing a catalog or expected scope.

## Trust rules

Pydantic boundaries reject unknown fields, coercion of strings/bools into
integers, non-finite numbers, missing fields, invalid coordinates, empty or
duplicate catalogs, negative prices and prices above MRP. Pages must match the
requested identity, date, page number, contiguous positions, total, result count
and `has_next`. Totals are bounded by the source's 24-position contract.

Coverage states:

| State | Meaning |
|---|---|
| `missing` | Page 1 has not yielded accepted evidence |
| `partial` | Page 1 accepted; at least one required later page is unaccepted |
| `complete` | All required pages accepted with consistent totals |
| `soft_fail_resolved` | Complete nonempty cell recovered after a malformed empty |
| `genuine_empty` | A validated page explicitly reports `total: 0` |

Repeated empties without `total` remain unmeasured after exhaustion. This follows
the approved plan and corrects the older D05 description, which would have
misclassified repeated malformed empties as genuine. A valid empty needs no
confirmation requests. Page 1 acceptance grants `first_screen`; full pagination
grants `full_search`. A partial cell can contribute first-screen metrics while
remaining excluded from full-search metrics.

## Metric definitions

All multi-keyword aggregates use catalog `monthly_searches` as weight. Each
store/keyword/day is one exposure unit; the source supplies no store audience
weights. Fractions use the 0–1 scale. Organic and sponsored remain separate.

For eligible cells and one channel:

```text
slot share numerator   = sum(monthly_searches × target brand slot count)
slot share denominator = sum(monthly_searches × observed channel slot count)
presence numerator     = sum(monthly_searches for cells containing target brand)
presence denominator   = sum(monthly_searches for all eligible cells)
```

First-screen counts use positions 1–8; full-search counts use all accepted
positions and require full-search eligibility. These are shares of observed
channel slots, without rank discounting or stock weighting. A zero denominator
returns null. Thus a measured empty has presence zero and undefined slot share;
an unmeasured cell supplies neither numerator nor denominator. Every ratio
returns `value`, `numerator`, and `denominator`. Coverage also exposes expected
cell count, states, eligible counts and eligible/expected search-volume weight.

Daily trends preserve date gaps as null metrics. Endpoint comparisons intersect
eligible `(canonical store, keyword)` cohorts on scope start/end; missing cells
cannot create a false decline. A one-day scope has no comparison cohort.
Comparison includes previous/current ratios, matched cell count and absolute
fraction deltas. Losses report channel-specific share declines or decreases in
target slot counts within that matched eligible cohort. Each loss includes
`previous_count`, `current_count`, `count_delta`, `previous_presence`,
`current_presence`, `presence_delta` and volume-weighted lost slots, alongside
previous/current share ratios. A nonempty search followed by a validated empty
therefore reports the measured slot and presence loss while keeping its current
slot share null because there are no channel slots. Unmeasured searches remain
excluded from the cohort.

Competitor movement uses the same matched cohort. It reports channel shares,
volume-weighted gained slots and changed slot owners with store, keyword,
position, from/to dates and both attempt IDs. The dates bound the observed
change; they do not prove its onset or cause. In-place product changes under the
same brand/channel do not count as brand displacement.

Stock groups accepted observations by store/day/product across the selected
keywords. All true means `in_stock`, all false means `out_of_stock`, mixed means
`conflict`. Each observation retains keyword, position, page, cell coverage and
accepted attempt ID. Products observed elsewhere in the database form the known
Peakfuel product set; no observation for a selected store/day means `unknown`.
Unknown does not mean out of stock. This set is not a complete platform product
catalog. Stock observations may come from valid pages of partial cells and from
positions beyond the first screen, because stock is a product observation.

The SQL evidence supplies scoped cell counts, accepted observations and known
products. Python performs explicit aggregation over those returned rows. The
queries expose their parameters; source attempts hold the original bodies.
Task 2 should retain the scope, eligibility and formulas alongside the SQL when
presenting an explanation. The known-product query spans the database to avoid
treating absent product observations as stockouts.

## Response measurement and storage choice

`tests/test_source_contract.py::source_sizes` imports the unchanged provided mock
as a fixture and calls its deterministic `serp` function. It constructs the exact
valid response envelope and uses the source's `json.dumps(...).encode()` encoding.
It does not start the HTTP server or make a full crawl. The matrix covers S01,
S04 and S10; protein bar, dark chocolate and matcha powder; November 1 and 11;
and every valid page. Each envelope passes production validation.

Measured on this run:

| Measurement | Bytes |
|---|---:|
| Responses | 42 responses |
| Minimum | 125 |
| Median | 1,455.5 |
| Mean | 1,181.9524 |
| Maximum | 1,497 |
| 5,544 responses at measured mean | 6,552,744 |
| Three attempts × 5,544 × sample maximum | 24,898,104 |

These project raw body bytes only, excluding normalized rows, SQLite indexes,
WAL and filesystem overhead. The sample maximum is not a format-wide upper
bound. Actual valid requests are fewer than 5,544 when searches end early.
The measured scale supports SQLite BLOB bodies: roughly 6.6 MB for baseline raw
bodies and roughly 25 MB for the conservative sampled retry scenario. Keeping
bodies in the same database also keeps source links portable. No parallel raw
file implementation or digest-addressed filesystem store was built.

## Verification evidence

Dependencies live in `pyproject.toml`, with the resolved versions in `uv.lock`.
`uv sync --python 3.11` succeeded using CPython 3.11.9. Verification commands:

```powershell
uv run pytest -q
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy src
```

Final gate results: **38 tests passed in 4.53 seconds**; Ruff check passed;
Ruff format check reported fourteen files already formatted; strict mypy found
no issues in seven source files. `uv sync --locked --python 3.11` checked all
25 resolved packages. `git diff --check` exited zero, with line-ending warnings
for pre-existing root/protected-file modifications outside this task's edits.

The tests exercise SQLite and production validation/acquisition/analytics code.
Controlled HTTPX transports supply failures at the external HTTP boundary;
tests do not replace production normalization or invent full-crawl success.
Cases include strict validation, malformed/valid empties, source identity,
cross-page totals, alias catalogs, 1,848-cell initialization, raw-body persistence,
transaction rollback, cancellation, permanent failures, timeout exhaustion,
budget preservation, pacing, global cooldown, numeric/date Retry-After,
concurrency limits, catalog crash recovery, weighted denominators, nulls,
matched cohorts, partial eligibility, stock conflict/unknown semantics and
auditable competitor displacement.

`test_cli_http.py` runs the actual CLI in subprocesses against a local threaded
HTTP fixture. It waits for page 2, kills the process after page 1 committed,
restarts with the same database, and asserts preserved page-1 attempt identity,
one interrupted attempt, ten unique normalized rows and complete status.

A separate small real-source check ran:

```powershell
uv run python tests/run_source_slice.py --db "C:\Users\yashc\AppData\Local\Temp\opencode\peakfuel-source-slice-20261130.sqlite3"
```

The script starts and stops the unchanged supplied server. This run requested
S01/S04/S10, protein bar/matcha powder, November 11 only. Results: six cells,
five complete and one genuine empty, twelve accepted pages, fourteen attempts
including both catalogs, 72 placements, 15,422 raw bytes. Brawn owns sponsored
positions 1 and 5 for protein bar in sampled Bengaluru stores S01/S04. The saved
evidence contains S04 Peakfuel P001 out of stock at position 12. It also contains
S10 P003 out of stock at position 19. These observations show why stock should
retain provenance beyond first-screen positions. This check made no claim about
all stores/days or random failure rates.

SQLite `PRAGMA integrity_check` returned `ok`; `foreign_key_check` returned no
rows for that saved slice. `EXPLAIN QUERY PLAN` for a Bengaluru/date scope used
`cells_scope`, store/keyword primary keys, the placements `(cell_id,position)`
primary key and pages `(cell_id,page)` primary key. SQLite used temporary B-trees
for grouping/order. Known-product discovery scans `placements_product` and uses
a temporary distinct structure; acceptable at this dataset size, not a claimed
benchmark for daily production volume.

Manual review followed the review checklist without spawning agents. Review
found and fixed catalog revalidation after a crash and extra backoff on 429;
each has a regression test. No independent reviewer or full-source crawl ran.

## Task 1 review corrections

The review identified two defects: a saved final-attempt HTTP 200 body could be
discarded on restart before normalization, and loss rows could omit measured
nonempty-to-empty transitions because their current share has a zero denominator.
Both now have red-green regression coverage. No schema migration, budget reset
or new acquisition scope accompanies these fixes.

Focused regression command:

```powershell
uv run pytest -q tests/test_crawl.py tests/test_analytics.py -k "replay_final or matched_nonempty or cooldown_extension"
```

Before the fixes: seven failures and one pass. Failures reproduced discarded
received responses, failed normalization replay, `transient_exhausted:None` for
unvalidated saved bodies, and missing loss rows for both metric depths. After
the fixes: eight passed, 28 deselected. The cooldown-extension case already
passed; no production pacer change was needed. It suspends one worker in sleep,
extends the shared deadline from another worker, and verifies that the waiter
rechecks the deadline and waits through the extension.

Replay tests close and reopen a real SQLite DB at the body-commit boundary on
attempt three, forbid network dispatch, verify the original accepted attempt ID
and exactly three attempts, and run resume twice to check idempotence. A SQLite
trigger forces insertion failure on the second placement: normalized rows and
page linkage roll back, the received raw body survives, and replay succeeds
after removing the test trigger and reopening. Additional cases reject malformed
JSON, wrong source identity and empty bodies without `total`, preserving finite
budgets and concrete failure reasons. Analytics tests assert organic/sponsored
count and presence losses, null current share, weighted lost slots and matched
eligibility for first-screen and full-search scopes.

Full verification commands remain `uv sync --locked --python 3.11`,
`uv run pytest -q`, `uv run ruff check src tests`,
`uv run ruff format --check src tests` and `uv run mypy src`.
The review-fix verification run resolved and checked 25 locked packages;
**46 tests passed in 5.21 seconds**. Ruff check passed, format check reported
fourteen files already formatted, and strict mypy reported no issues in seven
source files. `git diff --check -- part2` exited zero. Changes for this review
are limited to `crawl.py`, `analytics.py`, their two test files and this report.
No commit or subagent was used.

## Limits and scale

One process owns acquisition. There are no leases, distributed queues, repair
passes, revision hashes, dataset hashes or automatic exhausted-page resets.
Catalogs and scope stay fixed for a database. The synchronous SQLite writes are
short and run on the crawler event loop; larger ingest workloads should move
batched writes behind an explicit writer. HTTPX timeouts bound individual I/O
operations rather than serving as a whole-crawl deadline. Raw bodies have no
separate size cap because this package targets the supplied bounded local API.

At 40 stores × 150 keywords × four runs/day, expect 24,000 cells and up to 72,000
baseline page requests/day. At this sample mean, raw bodies alone project to
about 85 MB/day before retries and database overhead. Separate scheduled runs,
coordinate a shared source rate limit across workers, define retention and
backups, observe missing/partial weighted coverage and retry reasons, and plan
an eventual Postgres migration with indexed cell/page uniqueness and batched
inserts. Add incremental aggregates after measuring query latency. Those are
deployment follow-ups, not infrastructure included in Task 1.
