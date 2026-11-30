# Peakfuel API contract

Task 2 exposes exactly four routes. Run from `part2/`:

```powershell
uv sync --locked --python 3.11
$env:PEAKFUEL_DB = "C:\path\to\peakfuel.sqlite3"
uv run uvicorn peakfuel.api:app --host 127.0.0.1 --port 8000
```

`create_app(db_path=None, *, provider=None)` is the application factory in
`peakfuel.api`. An explicit path overrides `PEAKFUEL_DB`; the final default is
`peakfuel.sqlite3` relative to the process working directory. Each operation opens
a read-only SQLite snapshot. Startup and health do not require a database or
provider key. The API never loads `.env` files. Use a Vite development proxy for
`/api` and `/health` when integrating the frontend. No frontend assets, CORS
middleware, documentation routes, or additional API routes are installed.

## Routes

| Method | Path | Response |
|---|---|---|
| GET | `/health` | `{"status":"ok"}`: process liveness, independent of dataset/provider readiness |
| GET | `/api/dashboard` | `Dashboard`: metrics, catalogs, normalized scope, SQL references, definitions and warnings |
| GET | `/api/evidence` | `EvidenceResponse`: one page of exact SQL results and pagination metadata |
| POST | `/api/ask` | `AskResponse`: interpreted intent, deterministic answer, analytical results and paginated evidence |

All public response models live in `src/peakfuel/api_models.py`. Null fields are
serialized. Ratios, coverage, comparisons, losses, stock observations and
competitor changes have individual typed models. SQL result rows are dictionaries
of JSON scalars with the exact SQL column names; they contain no binary bodies.

## Shared filters

Dashboard and evidence accept these query parameters. Ask accepts the same fields
inside its JSON `filters` object.

| Field | Type/default | Meaning |
|---|---|---|
| `start` | ISO date; omitted | Inclusive start; default `max(dataset_start, end - 6 days)` |
| `end` | ISO date; omitted | Inclusive end; default maximum expected cell date in the selected DB |
| `city` | catalog string or null | Exact catalog spelling |
| `stores` | repeated strings / JSON array; empty | Canonical store filters; catalog aliases such as S07 normalize to S03 |
| `keywords` | repeated strings / JSON array; empty | Exact catalog spellings |
| `depth` | `first_screen` | `first_screen` or `full_search` |

Example: `/api/dashboard?start=2026-11-09&end=2026-11-10&stores=S01&stores=S03`.
Use repeated parameters, not comma-separated strings. Empty arrays mean all
catalog entries consistent with the other filters. Filters intersect; a store
outside the selected city is a validation error. Unknown entities, unknown query
parameters, duplicate scalar query parameters, inverted dates, dates outside
the dataset and windows longer than 366 days return 422. No unknown entity is
dropped. The default as-of date describes the dataset's expected grid, not the
latest successful request and not the wall clock.

`scope` is always the effective normalized selection. Catalogs remain global to
the selected database and include aliases, city options, keyword weights and
`dataset_start`/`dataset_end`. Do not infer catalogs from measured placements.

## Dashboard

The complete object has these fields:

| Field | Contract |
|---|---|
| `scope` | `{start,end,city,stores,keywords,depth}` |
| `catalogs` | `{dataset_start,dataset_end,cities,stores,keywords}`; stores include `store_id,canonical_id,name,city`; keywords include `keyword,monthly_searches` |
| `coverage` | `expected`, observed `states` counts, `first_screen_cells`, `full_search_cells`, and corresponding `*_weight` ratios |
| `visibility` | Separate `organic` and `sponsored`; each has `slot_share`, `presence`, `eligible_cells`, `evidence` SQL reference |
| `daily_trend` | One `{day,visibility,coverage}` per calendar day, including null gaps |
| `comparison` | `start,end,matched_cells,previous,current,organic,sponsored`; channel deltas have `slot_share_delta,presence_delta` |
| `losses` | Store/keyword/channel, previous/current ratios, counts, presence, deltas, weighted lost slots and SQL reference |
| `stock` | Store/day/product/title/state with accepted `observations` carrying `attempt_id`, keyword, page, position and cell eligibility |
| `competitor_movement` | Brand/channel shares, weighted slot gain, share delta and slot changes carrying both endpoint attempt IDs |
| `evidence` | Three `{id,sql,params}` references; no raw result arrays |
| `formulas` | Definitions keyed by `slot_share,presence,coverage,comparison,depth,stock` |
| `warnings` | Plain text qualifications; render visibly |

Every ratio is `{value: number|null, numerator: number, denominator: number}`.
Ratios use fractions, not percentages. Coverage `states` only includes states that
occur; absent state keys mean a count of zero. This rule does not apply to metric
values. Preserve null chart gaps and distinguish them from measured zero.

This representative JSON is a **field projection** of the deterministic API test
fixture for S01 on November 9–10. The fixture accepts a first screen of eight
Peakfuel results on November 9, leaves its next page unfinished, and accepts an
explicit empty on November 10. SQL references and unrelated dashboard fields are
omitted from this excerpt; the server returns the complete contract above.

```json
{
  "scope": {
    "start": "2026-11-09", "end": "2026-11-10", "city": null,
    "stores": ["S01"], "keywords": [], "depth": "first_screen"
  },
  "coverage": {
    "expected": 2, "states": {"partial": 1, "genuine_empty": 1},
    "first_screen_cells": 2, "full_search_cells": 1,
    "first_screen_weight": {"value": 1.0, "numerator": 184000.0, "denominator": 184000.0},
    "full_search_weight": {"value": 0.5, "numerator": 92000.0, "denominator": 184000.0}
  },
  "visibility": {
    "organic": {
      "slot_share": {"value": 1.0, "numerator": 552000.0, "denominator": 552000.0},
      "presence": {"value": 0.5, "numerator": 92000.0, "denominator": 184000.0},
      "eligible_cells": 2
    },
    "sponsored": {
      "slot_share": {"value": 1.0, "numerator": 184000.0, "denominator": 184000.0},
      "presence": {"value": 0.5, "numerator": 92000.0, "denominator": 184000.0},
      "eligible_cells": 2
    }
  }
}
```

On the empty day alone, slot share has `{value:null,numerator:0,denominator:0}`
while presence is measured zero. On a wholly missing selection, both metrics
have null values. A partial search may support first-screen metrics; it cannot
support full-search metrics. Stock may use accepted positions beyond eight and
accepted pages from partial searches, regardless of the visibility depth.

## Evidence

Additional query parameters: `query_id` defaults to `cells`; `limit` defaults to
100 with range 1–200; `offset` defaults to zero and must be nonnegative.

| Query ID | Rows and scope |
|---|---|
| `cells` | Scoped cell identity, status, reason, eligibility, keyword weight and channel slot/target counts; counts follow selected visibility depth |
| `observations` | Scoped accepted placements at all positions, including cell eligibility and accepted attempt IDs; used for stock and comparison provenance |
| `known_products` | Database-wide distinct observed Peakfuel product IDs and titles; intentionally independent of selected scope |
| `source_attempts` | Scoped search attempts, including failed attempts and accepted-empty attempts; identity, page state, accepted attempt ID, status, outcome, error and timestamps |

The following `query` object is representative of the test fixture's first
known-product page. It is nested in `{scope,query,warnings}`. SQL and parameters
are the actual paginated statement, so executing them reproduces `rows`.

```json
{
  "id": "known_products",
  "sql": "SELECT * FROM (SELECT DISTINCT product_id,title FROM placements WHERE brand=? ORDER BY product_id,title) LIMIT ? OFFSET ?",
  "params": ["Peakfuel", 1, 0],
  "rows": [{"product_id": "P1", "title": "Bar 1"}],
  "total_rows": 8, "offset": 0, "limit": 1, "next_offset": 1
}
```

Follow `next_offset` with the **same returned scope** and query ID until null.
Each request is a separate SQLite snapshot; pagination while crawling can change
row counts. For a stable export, query a quiescent database. No arbitrary SQL
input or raw attempt-body route is exposed. Bodies remain in SQLite and can be
audited locally by the returned attempt IDs.

## Ask

```json
{
  "question": "What was our organic presence yesterday?",
  "filters": {"end": "2026-11-10", "stores": ["S01"], "depth": "first_screen"}
}
```

The question must contain non-whitespace text and be at most 2,000 characters.
The provider receives only the question, catalogs, selected scope and as-of date.
It receives no metrics, raw bodies, arbitrary SQL or capability to execute tools.

Validated intent fields are:

```json
{
  "intent": "presence", "period": "yesterday", "start": null, "end": null,
  "city_mode": "inherit", "stores_mode": "inherit", "keywords_mode": "inherit",
  "city": null, "stores": [], "keywords": [], "depth": null,
  "channel": "organic", "grouping": "overall", "metric": "presence",
  "clarification": null
}
```

Intents are `visibility`, `presence`, `losses`, `stock`, `competitors`, `coverage`,
`explain`. Visibility uses `slot_share`; presence uses `presence`. The other
intents return their analytical sections rather than inventing a new metric.
Stock represents product observations across channels. `channel` selects separate
visibility/claim, loss and competitor channels; supporting visibility objects
retain both channels for audit. It does not filter stock observations or coverage.
`grouping` supports `overall,day,city,store,keyword` for visibility, presence and
coverage; other intents require overall. At most 100 groups are accepted.

Periods are `selected`, `absolute`, `today`, `yesterday`, `last_7_days`.
Absolute requires both dates; other periods forbid explicit dates. Relative
periods use the selected scope's end date. Last seven days includes that day.
An out-of-bounds relative range requests clarification instead of being clipped.
Provider intents require `city_mode`, `stores_mode` and `keywords_mode` independently:

| Mode | Value requirement | Effect |
|---|---|---|
| `inherit` | `city:null`; stores/keywords `[]` | Keep that UI filter |
| `set` | Nonempty city string or nonempty stores/keywords array | Replace that UI filter; validate catalog entries |
| `all` | `city:null`; stores/keywords `[]` | Remove that filter without enumerating catalog entries |

For example, with Bengaluru selected, an all-city intent uses
`"city_mode":"all","city":null`. It includes Pune too, subject to other
explicit filters. To remove selected stores or keywords, use their respective
`all` modes as well. Filters still intersect: an all-city request retaining a
store selection requests clarification, rather than silently answering for those
stores' cities. The provider instructions describe this conflict and require
clarification unless clearing stores was also requested. All-store mode removes
the store filter but retains the city filter unless its mode is also `all`.

Missing modes, `set` with an empty value, and `inherit`/`all` with a nonempty value
request clarification. Effective scope changes carry a warning. These required
fields change the provider intent and returned non-null `intent` contracts;
injected adapters must supply them. Dashboard/evidence query filters and the
client's `AskRequest.filters` contract remain unchanged. Old provider output
without modes fails safely with clarification.

`AskResponse` always contains `status,answer,scope,intent,results,evidence,
source_attempt_ids,source_attempts_total,formulas,warnings`.

- `status=answered`: `intent` is the validated selection. Each result has
  `group,scope,coverage` and nullable `visibility,comparison,losses,stock,
  competitor_movement,total_rows`, plus `truncated`.
- Visibility, presence and explain return visibility plus matched comparison.
  Coverage returns coverage. Other intents populate their corresponding list.
- Numerical prose comes from analytics values using deterministic rendering.
  Null ratios are `unmeasured` without eligible cells or `undefined (zero
  denominator)` with measured cells; model prose is never used
  as a factual answer. Source numbers remain available in the typed results.
- Each of four evidence pages carries exact SQL, parameters and rows, with a
  default cap of 100. Results use the complete analytical scope. Continue evidence
  through `/api/evidence`. `source_attempt_ids` lists IDs from the included attempt
  page only; `source_attempts_total` counts all scoped search attempts.
- Loss, stock and competitor result lists cap at 100 rows, with actual
  `total_rows` and `truncated=true` when necessary. Narrow filters for remaining
  analytical rows; raw evidence itself supports pagination.
- `status=clarification`: no claims, results, SQL pages or attempt IDs are
  produced. `intent=null`, `scope` remains the UI selection, and `answer` explains
  what must be clarified. Invalid enums, extra fields, unsupported groupings,
  unknown entities, invalid dates and provider refusals take this path.

## Provider configuration and errors

Supply `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` in the server environment, plus an
explicit `PEAKFUEL_MODEL` that the selected provider supports. If both keys are
present, set `PEAKFUEL_PROVIDER=openai` or `anthropic`. There is no automatic
provider/model fallback. No key means dashboard still works and ask returns 503.
Do not put provider credentials in frontend variables or requests.

Errors use a consistent envelope:

```json
{
  "error": {
    "code": "ask_unavailable",
    "message": "Set OPENAI_API_KEY or ANTHROPIC_API_KEY on the server and PEAKFUEL_MODEL.",
    "fields": []
  }
}
```

HTTP 422 indicates invalid client input; 503 indicates missing provider
configuration or unavailable/uninitialized dataset; 502 indicates provider HTTP,
transport, malformed-envelope or incomplete-generation failure. Messages never
include credentials, provider bodies or raw request input. HTTP 404/405 also use
this envelope. HTTP 200 clarification is distinct from a failed provider call.
An explicit Anthropic `stop_reason:"refusal"` or OpenAI message refusal returns
HTTP 200 with `status:"clarification"`, empty results/evidence and the original
UI scope. Provider refusal text is not copied into the answer. Truncation and
malformed envelopes remain 502 failures.
