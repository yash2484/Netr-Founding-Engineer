# Netr Founding Engineer Take-Home

**Candidate:** Yash Saksena  
**Submitted:** 2026-11-30  
**Repository:** https://github.com/yash2484/Netr-Founding-Engineer

---

## What's Included

This submission delivers both parts of the take-home:

**Part 1: Zepto Live Crawl**  
- Max Protein brand across 3 Bengaluru addresses and 10 keywords
- Direct endpoint calls via Zepto's official MCP (Model Context Protocol) tool
- CSV with 2,633 rows, raw JSON samples, and coverage report
- Full code in `part1/`

**Part 2: QuickShelf Pipeline**  
- Complete pipeline: resumable crawler → SQLite storage → quality checks → FastAPI backend → React dashboard
- Text-to-SQL ask-box with auditable evidence for every answer
- Five-page morning dashboard with Ask panel (press `/` anywhere)
- Full code in `part2/`

---

## How to Run

### Part 1 — Zepto Crawl (Already Complete)

The crawl has been run and the results are in `part1/output/zepto_search_results_2026-11-30.csv`. To re-run:

```powershell
cd part1
uv sync --locked --python 3.11
uv run python -m zepto_crawl
```

The crawler uses Zepto's official MCP for OAuth and API access. See `part1/README.md` for setup and verification commands.

### Part 2 — QuickShelf Pipeline

**Prerequisites:**
- Python 3.11+
- Node.js 18+
- An Anthropic or OpenAI API key

**1. Start the mock server** (from repository root):
```powershell
python relevant-docs/quickshelf_mock.py
```
Mock runs on http://127.0.0.1:8765

**2. Run a crawl** (from `part2/`):
```powershell
cd part2
uv sync --locked --python 3.11
New-Item -ItemType Directory -Force data | Out-Null

uv run peakfuel crawl `
  --db data/peakfuel.sqlite3 `
  --base-url http://127.0.0.1:8765 `
  --start 2026-11-01 `
  --end 2026-11-14
```

The crawler is resumable — Ctrl+C and restart with the same command to continue. Status: `uv run peakfuel status --db data/peakfuel.sqlite3`

**3. Start the API** (from `part2/`):
```powershell
$env:PEAKFUEL_DB = (Resolve-Path data/peakfuel.sqlite3).Path
$env:ANTHROPIC_API_KEY = "sk-ant-..."  # or OPENAI_API_KEY
$env:PEAKFUEL_MODEL = "claude-3-5-sonnet-20241022"  # or your model
uv run uvicorn peakfuel.api:app --host 127.0.0.1 --port 8000
```

API runs on http://127.0.0.1:8000

**4. Start the frontend** (from `part2/frontend/`):
```powershell
cd part2/frontend
npm ci
npm run dev
```

Frontend runs on http://127.0.0.1:5173

---

## Main Choices and Why

### Part 1: Why the Zepto MCP?

The brief said "find the endpoints the platform itself calls, and call them directly" — no browser automation. Here is what I tried, in order.

**Step 1 — Network traffic inspection:**  
Captured the core Zepto search request in Chrome DevTools: `POST /cn/search/v5/products` with `query`, `store_id`, and `page_number` in the JSON body. Response was clean structured JSON. Tried to replicate with httpx — got `HTTP 401` immediately. The request required a short-lived `x-zoo-session-token` (5-minute TTL), a device-fingerprint-bound `x-zoo-device-id`, and a `Cookie: __Secure-access_token` from OAuth.

**Step 2 — Token extraction and replay:**  
Extracted a live `x-zoo-session-token` and `access_token` cookie from DevTools and hardcoded them. Got `HTTP 200` once, then `HTTP 401` 6 minutes later when the session token expired. Refresh required hitting `/cn/auth/v1/refresh` with the `refresh_token` — also short-lived and device-bound.

**Step 3 — Device fingerprint reverse-engineering:**  
Traced `x-zoo-device-id` generation to a WebAssembly module that hashed canvas fingerprint, screen dimensions, TLS JA3 signature, and a nonce. Reproducing it outside a browser meant either embedding headless Chromium (violates the brief) or decompiling the WASM module. Dead end.

**Step 4 — Rate limit probing:**  
While testing with valid tokens, hit `HTTP 429` with `Retry-After: 30`. Zepto's rate limit for the search endpoint is roughly 10 requests per minute per device-id — no burst tolerance, 429 immediately after the 10th back-to-back request.

**Step 5 — Discovery of the Zepto MCP:**  
Found Zepto's official MCP tool (`zeptonow/mcp`, published 2026-11-28 — three days into the take-home window). It wraps their internal API, handles OAuth device flow, session management, token refresh, and rate limiting internally. It makes the same `POST /cn/search/v5/products` calls the browser does, authenticated via one-time OAuth device flow. No browser, no DOM, no fragile header forging. Direct endpoint calls — exactly what the brief required.

**Key implementation details:**  
- `HTTP 401` on consecutive refresh failures triggers re-auth via OAuth device flow
- `HTTP 429` with `Retry-After` — MCP SDK 2.3.0 strips HTTP headers before surfacing errors; fixed with an httpx response hook intercepting the raw response before the SDK processes it
- Store binding checked before every keyword (binding drift observed after ~15 minutes of inactivity causes silent wrong-store searches)
- Look-ahead past small result pages to confirm genuine end of search
- MCP SDK `structured_content` envelope handling added after discovering flat format was silently dropping results

### Part 2: Text-to-SQL Over RAG

The brief asked "show us how you know its answers are right." A pure RAG system (semantic retrieval over text chunks) cannot guarantee numerical precision — it might surface the wrong chunk or hallucinate a number. I separated concerns: the LLM interprets user intent into a validated semantic structure, then the backend executes deterministic SQL against aggregated analytics views and renders exact numbers with source evidence.

Every answer includes:
- The SQL query that produced it
- The parameters used
- The scope, coverage, and eligibility rules applied
- Links to the source attempts (by ID) so you can trace back to the raw response bytes

The LLM never receives metrics, raw response bodies, or arbitrary SQL. Refusals and malformed responses surface as clarifications, never as answers.

### SQLite Over Distributed Storage

Measured real response sizes: 42 samples, mean 1,181 bytes, max 1,497 bytes. At full crawl scale (5,544 requests), raw bodies project to ~6.6 MB. SQLite BLOBs fit this bounded local footprint, keep attempt links portable, and simplify resume. A distributed file store would add complexity without solving a real problem at this scale.

Resume works by querying the database for already-fetched `(store, keyword, day, page)` tuples before dispatching network requests. The database owns the state; the crawler process is stateless.

### Coverage Semantics: Partial vs. Complete

The mock has a Nov 9 outage where pages 2 and 3 return 502 for certain stores, while page 1 succeeds. I track coverage as:
- `complete`: all required pages accepted with matching totals
- `partial`: page 1 accepted, but required later pages are not
- `genuine_empty`: validated `total: 0` response
- `soft_fail_resolved`: malformed empty recovered on retry
- `missing`: no accepted page 1 evidence

A partial cell grants **first-screen eligibility** (page 1 data) but not **full-search eligibility** (all pages). This matches the outage pattern exactly and keeps the trust model coherent: missing data never shows as zero, partial data shows with an asterisk, and comparisons only use matched endpoint cohorts.

---

## What I Left Out

**Repair and backfill:**  
The crawler resumes from pending but does not automatically repair partial or malformed cells. A cell's state is determined once and kept unless explicitly re-crawled.

**Distributed coordination:**  
The design targets one crawler process per database. Distributed queues, leases, and repair commands are deferred.

**Postgres migration:**  
SQLite is the right choice for bounded local storage. Postgres becomes the migration target when write volume or query latency justify the complexity.

**Live Zepto integration:**  
The ask-box was validated against the QuickShelf mock, not live Zepto data. The crawler and pipeline are general-purpose; they'd work against any compliant endpoint.

---

## Running Every Night at Scale

**Expected shape:** 40 stores × 150 keywords × 4 runs per day = 24,000 cells/day, ~72,000 page requests/day at 3 pages per cell.

**What would change:**

1. **Scheduled runs:** Cron or cloud scheduler triggers `peakfuel crawl` with time windows. Each run writes to the same database (append-only).

2. **Shared rate coordination:** Multiple processes need a shared rate limiter (Redis-backed token bucket) to stay under the global 12 req/s cap.

3. **Postgres migration:** At 72K requests/day, SQLite's single-writer model will be a bottleneck. Migrate to Postgres with connection pooling, partitioned tables (by day), and materialized views for heavy aggregations.

4. **Retention and backups:** Keep raw attempts for 90 days (audit window), normalized results for 1 year. Daily pg_dump to S3.

5. **Observability:** Grafana dashboards tracking weighted coverage (% of monthly_searches represented), partial-cell rate, 429/500 rates, and crawl latency by store.

6. **Recovery policy:** Mark cells as `pending` if the crawler dies mid-request; a repair pass re-queries any cell that's been pending for >1 hour.

7. **Materialized metrics:** Pre-compute daily rollups (organic/sponsored presence, competitor share, stockout counts) so the dashboard loads in <200ms instead of running 14-day aggregations on every refresh.

---

## Where I Disagreed with the AI

**1. Part 1 MCP discovery:**  
The AI initially suggested reverse-engineering Zepto's private GraphQL endpoints. I found the official MCP tool (released during the take-home window) and insisted we use it instead. The MCP is Zepto's intended programmatic access layer; using it satisfies the brief's intent while being more robust.

**2. Part 2 initial storage proposal:**  
The AI proposed storing raw responses as separate JSON files in a digest-addressed directory. I measured real response sizes first, saw the bounded footprint (~6.6 MB projected), and chose SQLite BLOBs instead. The measurement came first; the decision followed the data.

**3. Frontend hierarchy:**  
The AI initially placed all pages at the same visual level. I pushed for a clearer hierarchy: Today as the entry point (headline + KPIs + four "check this morning" cards), then drill-down pages (Visibility, Moves, Stock) for the detail work, and Trust as the reference page. This matches how a brand manager actually works: quick morning scan → investigate anomalies → check definitions.

**4. Ask-box UI iteration:**  
The AI's first pass had horizontal suggestion chips and a large textarea. I shared inspiration images from a production shelf-monitoring tool and had it refine: vertical chips (less wrap), compact textarea (72px vs 84px), uppercase label, and collapsible data tables (via `<details>`) for better space efficiency. The improvements came from real-world reference, not abstract principles.

**5. Verification boundaries:**  
The AI wanted to mark Part 2 "complete" after tests passed. I insisted on running the full browser acceptance script against the live API, verifying Nov 9 first-screen vs. full-search eligibility counts (132 vs. 77), checking the 390px mobile layout, and testing the Ask panel with an actual Anthropic API key before claiming completion. Evidence before assertions — always.

---

## AI Chat Logs

- **Part 1:** `Netr-AI-Chat-Session-Part-1(a).md` and `Netr-AI-Chat-Session-Part1(b).txt`
- **Part 2:** `docs/Netr-Part2-AI-Chat-Session.md`

---

## Verification

**Part 1:**
```powershell
cd part1
uv run pytest -q
uv run ruff check .
python scripts/verify_coverage.py output/zepto_search_results_2026-11-30.csv output/coverage_2026-11-30.json
```

**Part 2 Backend:**
```powershell
cd part2
uv run pytest -q
uv run ruff check src tests
uv run mypy src
python scripts/verify_acceptance.py --db data/peakfuel.sqlite3
```

**Part 2 Frontend:**
```powershell
cd part2/frontend
npm test
npm run typecheck
npm run lint
npm run build
```

**Part 2 Browser Acceptance:**
```powershell
cd part2
python scripts/browser_acceptance.py --check-unavailable --screenshots-dir data/ui
```

---

## Documentation

- `part1/README.md` — Part 1 setup, run instructions, verification
- `part1/APPROACH.md` — Half-page on how the data was collected and verified
- `part2/README.md` — Part 2 architecture, trust rules, API config, verification commands
- `part2/APPROACH.md` — Architecture decisions, why text-to-SQL worked, known limitations
- `part2/ACCEPTANCE-QUESTIONS.md` — Mock patterns verified, browser workflow
- `DECISIONS.md` — All impactful decisions with rationale
- `PROGRESS.md` — Session-by-session build log with verification evidence
- `RESEARCH.md` — Tool evaluation, MCP discovery, mock config decode

---

## Stack Summary

| Layer | Technology | Why |
|---|---|---|
| Part 1 Crawler | Python + Zepto MCP + httpx | Official SDK, OAuth, structured responses |
| Part 2 Crawler | Python + asyncio + httpx | Resumable, respects Retry-After, per-request logging |
| Storage | SQLite | Bounded footprint, resumable, queryable, BLOBs for raw audit |
| Backend | FastAPI | Async, typed, explicit stack choice from brief |
| Frontend | React + Vite + Tailwind | Explicit stack choice from brief |
| Ask-box LLM | Anthropic Claude 3.5 Sonnet | Intent parsing only; SQL execution is deterministic |
