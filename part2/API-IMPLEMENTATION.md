# Task 2 implementation and verification

Scope: Task 2 of the approved `2026-11-30-part2-peakfuel.md` plan. Implementation
stays in `part2/` API/ask modules, their tests, package dependencies/lock and these
two reports. Existing acquisition, storage, quality and analytics implementations
are unchanged. No root documents, protected files, Part 1, frontend, commits,
subagents or worktrees were changed or created by this task.

## Interfaces and execution

See [API.md](API.md) for routes, field contracts, example JSON, pagination and
provider configuration. `peakfuel.api:create_app` accepts a database path and
an injectable `IntentProvider`; `peakfuel.api:app` runs directly under Uvicorn.
Only the requested dashboard/evidence/ask/health routes are registered.

`api_models.py` defines Pydantic v2 boundaries for filters, effective scope,
catalogs, ratios, coverage, per-channel metrics, comparisons, losses, stock,
observations, displacement, intent, answers and errors. SQL rows retain exact
column names and scalar values rather than opaque arbitrary objects. Nulls are
preserved in serialization. Unknown input fields and catalog entities fail.

`api_service.Reader` opens the existing Analytics read-only path connection and
begins a transaction. Catalogs, metrics and evidence within one operation share
that snapshot. Sync route functions run in FastAPI's worker pool; ask's SQLite
context and rendering stages explicitly use Starlette's threadpool around the
async HTTP provider operation. A SQLite connection is created and closed within
the same thread. No connection is shared across requests or held over the model
call. The result stage rereads its own snapshot after interpretation.

Analytics is the sole metric/formula implementation. The API projects its
dictionary output into typed models. It adds catalog lookup, validation,
textual definitions, pagination and a source-attempt ledger query. It does not
recompute ratios or eligibility. Grouping calls Analytics on explicit subscopes;
it does not average ratios. The default date range ends at the expected dataset
maximum and covers seven days, clipped only at the dataset start. Explicit
invalid dates and entities never silently narrow to valid subsets.

Dashboard evidence contains SQL references without row copies. Ask evidence
returns at most 100 rows per query and paginates; analytical list results cap at
100 with explicit total/truncation. Reader retains SQL references rather than
extra raw result arrays. Existing Analytics still materializes complete scoped
SQL inputs and stock observations internally. Its current evidence interface
executes queries before returning templates; an evidence-only request therefore
does that work once before paginating. A future template-only analytics interface
could reduce this cost without duplicating SQL ownership. No performance claim
is made for production-scale data.

## Provider and numerical trust boundary

`ask_provider.IntentProvider.interpret(question, context)` is the single provider
interface. `HTTPIntentProvider` uses direct HTTPX requests for OpenAI Chat
Completions strict JSON Schema output or Anthropic Messages forced tool input.
The Anthropic tool is a schema carrier; there is no execution loop. External
response envelopes have typed Pydantic validation; exactly one completed intent
is required. Refusals, truncation, malformed output, oversized responses and HTTP
errors never become numerical answers. Responses are limited to 128 KiB and
HTTP operations have a 30-second timeout. No provider SDK was added.

Server configuration reads only environment variables, never dotenv files.
`PEAKFUEL_MODEL` is mandatory; both keys require `PEAKFUEL_PROVIDER`. Missing or
ambiguous configuration yields actionable 503 responses. There is no heuristic,
mock or silent production provider fallback. Deterministic tests inject an intent
adapter or HTTPX transport at the external boundary.

`ask.py` validates every returned intent again, including injected adapters.
Enums, dates, types, extra fields, entities, metric compatibility and supported
grouping are checked before analytics selection. Relative dates derive from the
selected dataset end supplied to the provider, never the execution date.
Unusable selections yield clarification without SQL/claims. Logs record fixed
violation categories and codes, never question content, provider bodies or keys.

The model chooses a semantic operation only. Numeric text uses the analytics
values, numerator and denominator directly; list answers expose typed exact
rows. Every answered response includes effective scope, formula definitions,
warnings, executable SQL/parameters/result pages and source-attempt references.
Partial, empty, missing and unknown stock states retain their analytics meaning.
The attempt ledger includes failed and accepted-empty searches, so an empty
search does not lose its provenance merely because it has no placements.

## Verification method

Tests were added before production modules. Initial targeted run had 24 failures
because the requested API/ask/provider modules did not exist. The first
implementation made those 24 pass. Expanded tests exposed silent duplicate
scalar filters; rejection now has regression coverage. A review of provider
response handling led to a red regression run with three failures and five
passes for malformed envelope fields. Typed envelope validation fixed the
uncaught AttributeError cases.

The deterministic evaluation suite covers all seven intents, all supported
groupings, unsupported intents and SQL fields, strict response types, unknown
entities, absolute date conflicts, dataset-relative periods, partial eligibility,
null versus zero, truthful loss-to-empty transitions, competitor changes with
both attempt IDs, stock unknowns, bounded evidence and list truncation. It
compares ask visibility/coverage directly against the dashboard for identical
scopes, and executes returned SQL/parameters against SQLite to reproduce rows.

Both provider request shapes are tested through fake HTTP transports, including
schema strictness, explicit model, authentication headers, tool selection,
malformed envelopes, invalid intents, output truncation, HTTP failures and size
limits. Provider configuration tests exercise no key, ambiguous keys, missing
model, invalid provider and explicit selection with both keys.

The real HTTP smoke test starts `python -m uvicorn peakfuel.api:app` as a child
process on loopback with a temporary initialized SQLite fixture and no provider
keys. It checks health, dashboard, evidence and the actionable ask 503 over TCP,
then stops the process. It does not replace the analytics service or claim a
live model call. The complete existing Part 2 test suite remains part of the
verification gate.

## Limits

No full crawl or live OpenAI/Anthropic request belongs to this task. No claim of
live semantic accuracy, deployed model compatibility or dual-provider live
success is made. Deterministic tests prove the server's validation, selection,
evidence and rendering behavior for supplied intent cases. A live model can
still misinterpret a natural-language question into a valid but unintended
intent; the explicit returned intent and scope make that reviewable. Human
semantic evaluation with representative questions is still needed for a chosen
production model.

API pagination spans independent snapshots. Keep acquisition quiescent when
auditing multiple pages. There is no dataset revision token or stable-page
snapshot protocol. The UI should inspect actual `coverage`, not assume a
successful HTTP response means complete acquisition. Numerical changes are
observations on matched endpoint cohorts and do not establish cause.

The local API has no authentication, quotas or deployment hardening; bind it to
loopback for the take-home. Stock/loss/competitor ask rows cap at 100 and require
narrower filters beyond that; evidence itself has continuation offsets.

## Final gate: 2026-11-30

All commands ran from `part2/`, except the Git whitespace check from the repository
root. CPython is the existing 3.11 environment. The locked runtime versions are
FastAPI 0.165.0, Starlette 1.10.0, Uvicorn 0.55.0, Pydantic 2.14.4 and HTTPX 0.28.1.

```powershell
uv sync --locked --python 3.11
uv run pytest -q --tb=short
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy src
# From the repository root:
git diff --check -- part2
```

Observed results:

| Gate | Result |
|---|---|
| Locked dependency sync | 31 packages resolved and checked; exit 0 |
| Full Part 2 pytest suite | **109 passed in 9.99 seconds**; exit 0 |
| Ruff lint | All checks passed; exit 0 |
| Ruff format | 21 files already formatted; exit 0 |
| Strict mypy | No issues in 12 source files; exit 0 |
| Scoped Git whitespace check | Exit 0 |

The 109 cases comprise the 46 existing tests plus 63 API/ask cases. The actual
Uvicorn TCP smoke test is included in that total. A final numerical-text
regression first failed because measured-empty share was described with the same
label as missing data; it now says `undefined (zero denominator)` for measured
cells and `unmeasured` when no cells qualify. Presence zero remains zero.

Read-only `EXPLAIN QUERY PLAN` ran on the existing Task 1 source-slice database
at `C:\Users\yashc\AppData\Local\Temp\opencode\peakfuel-source-slice-20261130.sqlite3`,
using its November 11 Bengaluru scope. The added `source_attempts` query uses
`cells_scope`, the stores primary key, `attempts_page` and the pages composite
primary key, with a temporary B-tree for ordering. Existing metric queries use
the cell-scope and placement/page indexes; database-wide known-product discovery
scans `placements_product` and uses a temporary distinct structure. No schema
or index change was necessary for this finite take-home dataset. These are query
plan observations, not measured latency or production scale benchmarks.

Manual review followed the requesting-code-review checklist in this session.
Reviewed boundaries included route registration, effective scope, SQL input
ownership, complete/partial/empty/null semantics, provider envelope handling,
source references, bounded delivery and configuration without credentials.
Review fixes have regression tests. There was no independent reviewer, consistent
with the requested prohibition on subagents. No full crawl or live model call ran.

## Task 2 review fixes: scope clearing and refusal parity

The review identified two verified defects. First, `None` city and empty
store/keyword arrays always inherited UI selections, making explicit all-scope
questions impossible to represent without enumerating the catalog. Second, an
Anthropic explicit refusal fell through the incomplete-tool check and returned
502 instead of clarification.

`QuestionIntent` now requires independent `city_mode`, `stores_mode` and
`keywords_mode` fields, each restricted to `inherit`, `set` or `all`. Inherit
preserves a UI selection; set replaces it with validated nonempty catalog values;
all removes that dimension's filter without enumerating entities. Inherit/all
require a null city or empty lists. Contradictory mode/value pairs and missing
modes fail into clarification. This changes only the provider intent/returned
intent contract; dashboard/evidence filters and `AskRequest.filters` stay the
same. The provider prompt and both outgoing schemas describe these choices.

Filters still intersect. An all-cities intent retaining a nonempty store filter
requests clarification, because it could otherwise answer only for those stores'
cities. Explicit all-store mode retains the selected city unless city mode is
also all. The returned scope and scope-change warning describe the effective
selection. Existing set/inherit behavior is covered by numerical tests.

Anthropic `stop_reason=refusal` now raises `InvalidIntent` before checking for a
tool result. The existing ask handler turns that into HTTP 200 clarification
with no results/evidence and the original UI scope. Provider refusal text never
enters the answer. OpenAI's existing refusal behavior stays consistent; malformed
envelopes, truncation and HTTP errors retain their 502 behavior.

The first review-regression run reported **4 failed, 8 passed**: three explicit
all-dimension cases failed because the old schema could not express their modes,
and Anthropic refusal returned 502. After implementation, the numerical fixture
proves Bengaluru organic share 1 and Pune share 0 aggregate to **0.5** when city
mode is all. Separate store- and keyword-clearing cases also produce 0.5, with
exact numerator 600 and denominator 1200. Both adapters are exercised through
mocked HTTP with the mode enums/required fields and prompt instructions checked;
clearing all three dimensions returns 0.25 over the complete four-cell fixture.
Additional cases cover incompatible modes, inherited-store conflicts, missing
modes, set/inherit semantics and explicit refusal parity through the actual API.

Verification commands from `part2/`:

```powershell
uv sync --locked --python 3.11
uv run pytest -q tests/test_ask.py tests/test_api.py --tb=short
uv run pytest -q --tb=short
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy src
```

Observed final results: **83 focused tests passed in 14.20 seconds**;
**129 full-suite tests passed in 28.28 seconds**; Ruff lint passed; format check
reported 21 files already formatted; strict mypy found no issues in 12 source
files. Locked sync resolved and checked 31 packages. All commands exited zero.
The review adds 20 cases to the prior 109-test suite. No dependencies changed,
no live model calls or full crawl ran, and no commits or subagents were used.
Live-model semantic interpretation remains a limitation: deterministic tests
verify the explicit intent contract and numerical execution, not a model's
accuracy at selecting modes for arbitrary natural-language questions.
