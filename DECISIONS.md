# DECISIONS.md

Impactful decisions and assumptions for the Netr take-home. The Part 1 entries
retain their historical proposal status. The implemented Part 2 entries below
record the accepted choices and their corrections.

---

## Decision Log

### D01 — Part 1: Direct API calls, not browser automation
**Choice:** Call Zepto's internal XHR endpoints directly from Python.
**Alternatives:** Browser MCPs (quickcommerce-mcp, zepto-cafe-mcp, Zepto's official MCP at github.com/zeptonow/mcp).
**Why:** The brief is explicit: "Don't just drive a real browser. Find the endpoints the platform itself calls, and call them directly." All three browser-automation tools are disqualified on this basis. The official Zepto MCP (`zeptonow/mcp`) is noted as an additional option to present post-submission, not as the solution.
**Discovery method:** Chrome DevTools Network tab for the initial endpoint find; REA (`capture_browser_scenario` or CDP inspection) as fallback if the calls are obfuscated.
**Date:** 2026-11-27

---

### D02 — Part 2 storage: measured SQLite raw bodies
**Choice:** SQLite stores normalized data, attempts and exact response bodies as
BLOBs for the bounded local source.
**Alternatives:** Postgres, DuckDB, plain JSON files.
**Why:** The implementation measured 42 valid source envelopes before choosing a
format: mean 1,181.9524 bytes and maximum 1,497 bytes. The projected raw body
size is about 6.6 MB at 5,544 requests and about 25 MB for three attempts at the
sampled maximum. SQLite needs no service, survives kill-and-restart, supports
the analytics queries, and keeps source links portable. The initial rough
estimate was replaced by this measurement.
**Date:** 2026-11-30

---

### D03 — Part 2 ask-box: semantic intent over approved SQL
**Choice:** The ask-box interprets a question into a validated semantic intent.
The server selects approved parameterized SQL, runs it through Analytics, and
renders the numerical answer from the result.
**Alternatives:** RAG over raw text chunks; pure LLM memory; hybrid SQL + embeddings.
**Why:** The brief asks how an answer is known to be right. The approved SQL,
parameters, result rows, formulas and source attempts are inspectable, while the
model cannot execute arbitrary SQL or supply numerical prose. Pure RAG cannot
reliably compute the required aggregations. This decision is accepted and is
implemented by the API and ask-box contract.
**Date:** 2026-11-30

---

### D04 — S07 canonicalization at ingest with alias metadata
**Choice:** When acquisition receives S07, it maps the cell to S03 immediately.
The catalog still preserves S07 as an alias with `canonical_id=S03`.
**Alternatives:** Store both, deduplicate in views; note S07 in the coverage report.
**Why:** S07 is an alias of S03 with identical coordinates and SERP. Canonical
storage prevents double-counting while retained alias metadata keeps catalog
and filter behavior explainable.
**Date:** 2026-11-30

---

### D05 — Malformed empties stay unmeasured
**Choice:** When a search returns `200 OK, results:[], has_next:false` without
`total`, retry the same cell/page within the global three-attempt budget. A
filled valid response is `soft_fail_resolved`; repeated malformed empties are
exhausted and remain unmeasured. Only a validated `total: 0` is
`genuine_empty`.
**Alternatives:** Treat all empty 200s as genuine; use a heuristic (e.g. known-empty keywords).
**Why:** Re-querying gives transient malformed responses a bounded recovery
path, but repetition cannot prove that a response without `total` is genuine.
The earlier wording would have promoted repeated malformed empties to genuine
empties, so the implemented trust rule requires the source's explicit
`total: 0`.
**Date:** 2026-11-30

---

### D06 — Bounded retries and source-specific partial coverage
**Choice:** Apply the bounded retry budget to retryable HTTP, transport and
validation failures for every scope. When page 1 is accepted but required later
pages remain unaccepted, mark the cell `partial` and retain first-screen
eligibility. The Nov 9 mock outage is one source-specific example, not a
hard-coded acquisition rule.
**Alternatives:** Discard all data for affected cells; retry indefinitely.
**Why:** Page 1 represents the first screen and can carry useful measured
signal. The state communicates the missing later evidence without showing the
cell as zero. Retry exhaustion remains explicit in the page and cell reason.
**Date:** 2026-11-30

---

### D07 — Part 2 frontend: React + Vite + Tailwind over FastAPI + Jinja
**Choice:** React (Vite + Tailwind) for dashboard; FastAPI as the backend API layer.
**Alternatives:** Streamlit (faster to build); FastAPI + Jinja2 templates; plain HTML.
**Why:** Explicit stack choice confirmed by Yash. React gives a more credible product demo for a founding engineer hire. Streamlit noted as fallback if time-pressed on Day 3+.
**Date:** 2026-11-30

---

### D08 — LLM key: support both providers with explicit selection when needed
**Choice:** Read `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` from the environment.
With one key, the provider can be inferred. When both keys are set,
`PEAKFUEL_PROVIDER` must explicitly select `openai` or `anthropic`.
`PEAKFUEL_MODEL` is always required and there is no default or silent fallback.
**Alternatives:** Hardcode one provider; require a `MODEL_PROVIDER` env var.
**Why:** The brief allows the evaluator to supply its own provider key. Explicit
selection avoids a hidden preference when both keys exist, and explicit model
selection makes compatibility visible. No provider preference is encoded.
**Date:** 2026-11-30

---

### D09 — Part 1 pagination: crawl until an empty page
**Choice:** For each (locality, keyword), call `search_products` from `pageNumber` 0 upward until a page returns zero products. Save every page, including the empty one. Safety cap: 15 pages.
**Alternatives:** A fixed 3 pages (the 2026-11-27 version of this decision, which assumed QuickShelf's 8-per-page layout).
**Why:** Validated 2026-11-28: MCP pages hold 10 rows, `pageNumber` starts at 0, and depth changes day to day (84 results for Koramangala `protein bar` on 11-28, 90 on 11-27), so a fixed page count either truncates or over-requests. The full list costs about 9 pages per search, roughly 270 search calls per crawl. Positions past about 20 carry little shelf value (background.md: positions 1–8 are the first screen) and the writeup says so, but they are cheap to collect and useful as data.
**Date:** 2026-11-28

---

### D10 — Part 1 brand: every search result, brand on every row
**Choice:** The CSV holds every search result for all brands. `brand` comes from `get_product_details`, called once per unique `productVariantId` and cached across localities and crawl days. The chosen brand (default "Max Protein") is a config value for the summary, not a row filter.
**Alternatives:** Only the chosen brand's rows; resolve brand only for likely target-brand rows and leave the rest blank; parse brand from the product name.
**Why:** The brief's CSV has a `brand` column on every row, and a position only means something next to the rows around it (background.md: "Who took my slots"). Name parsing is wrong in practice: "RiteBite Max Protein ..." has brand "Max Protein". `brandId` was identical across stores, so one call per variant is enough. Cost: roughly 1,000 detail calls on the first crawl (about 50 minutes at 3 s spacing), close to zero on later days.
**Date:** 2026-11-28

---

### D11 — Part 1 sponsored: report `isAd` as returned, flag in-page repeats
**Choice:** `sponsored` = `isAd` mapped to yes/no. An extra `duplicate_of_position` column marks a variant repeated within the same search. The writeup states that `isAd` was false on every validated row; Yash spot-checks the storefront (Yelahanka `chips`, Koramangala `peanut butter`) for Ad badges at the repeated slots.
**Why:** The MCP response carries no other ad signal. Repeats at position 10 suggest ad placements with the flag stripped; the extra column shows them without asserting a guess as fact.
**Date:** 2026-11-28

---

### D12 — Part 1 MCP client: low-level session, read-only tool allowlist
**Choice:** Python `mcp` SDK `ClientSession` over `streamable_http_client`, with OAuth through `OAuthClientProvider` (dynamic client registration, PKCE, phone and OTP in the browser, refresh tokens). Tokens are stored outside the repo. The client wrapper refuses any tool other than `get_location_serviceability`, `search_products` and `get_product_details`, and asks for read scopes only. Localities run one at a time, and the primary store ID is re-bound and checked before every keyword.
**Why:** The MCP places real orders, so a coding mistake must not be able to reach cart or order tools. `mcp.Client` adds a response cache, and a crawler must never return stale results. The location binding is session-wide, so crawling localities in parallel would mix stores.
**Date:** 2026-11-28

---

## Minor Decision Log

| # | Decision | Rationale |
|---|---|---|
| m01 | Search-volume-weighted aggregates use `monthly_searches` from `/v1/keywords` | Required by background.md; ensures "protein bar" (92k) counts proportionally more than "matcha powder" (2.4k) |
| m02 | Organic and sponsored visibility tracked in separate columns/views, never combined | background.md explicit: "keep the two apart; a single combined number hides the difference" |
| m03 | Per-request outcome logged with status, error category, attempt timing and Retry-After | Coverage reports must distinguish missing, partial and exhausted work, and operators need the attempt ledger to diagnose retry and resume behavior. |
| m04 | S10 (Baner) gets a per-request timeout of ~10s + lower concurrency slot | 30% chance of 8s stall; without a timeout, one slow request blocks a concurrency slot indefinitely |
| m05 | `moved` field in mock config is `null` — no store redirect logic needed currently | Decoded from _BLOB; no action required unless mock is updated |
