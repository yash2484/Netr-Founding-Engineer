# DECISIONS.md

Impactful decisions and assumptions for the Netr take-home. All entries marked [PROPOSED] until accepted by Yash; accepted entries drop that tag.

---

## Decision Log

### D01 — Part 1: Direct API calls, not browser automation
**Choice:** Call Zepto's internal XHR endpoints directly from Python.
**Alternatives:** Browser MCPs (quickcommerce-mcp, zepto-cafe-mcp, Zepto's official MCP at github.com/zeptonow/mcp).
**Why:** The brief is explicit: "Don't just drive a real browser. Find the endpoints the platform itself calls, and call them directly." All three browser-automation tools are disqualified on this basis. The official Zepto MCP (`zeptonow/mcp`) is noted as an additional option to present post-submission, not as the solution.
**Discovery method:** Chrome DevTools Network tab for the initial endpoint find; REA (`capture_browser_scenario` or CDP inspection) as fallback if the calls are obfuscated.
**Date:** 2026-11-27

---

### D02 — Part 2 storage: SQLite
**Choice:** SQLite for all Part 2 storage.
**Alternatives:** Postgres, DuckDB, plain JSON files.
**Why:** Zero infrastructure — no server to start alongside the app. Survives kill-and-restart natively (the DB file persists). Queryable, so the checks layer and ask-box can run SQL directly. The crawl volume (5,544 max requests, ~1–2 MB of results) fits trivially.
**Date:** 2026-11-27

---

### D03 — Part 2 ask-box: Text-to-SQL over RAG
**Choice:** Ask-box generates SQL against pre-defined aggregated views, runs it, and narrates the result.
**Alternatives:** RAG over raw text chunks; pure LLM memory; hybrid SQL + embeddings.
**Why:** The brief specifically asks "show us how you know its answers are right." Text-to-SQL answers that directly — the SQL is auditable and the numbers are exact. Pure RAG cannot reliably compute aggregations (e.g. "weighted visibility share across stores this week") or guarantee precision on numerical queries. The key business questions (visibility trend, stock alerts, competitor movement) are all aggregation queries, not fuzzy recall. Each answer will display the source numbers or SQL that produced them.
**Date:** 2026-11-27

---

### D04 — S07 dedup at ingest, not at query time
**Choice:** When the crawler receives S07 as a store, map it to S03 immediately at ingest. Store nothing under S07.
**Alternatives:** Store both, deduplicate in views; note S07 in the coverage report.
**Why:** S07 is an alias of S03 (identical lat/lng, identical SERP — confirmed from decoded mock config). Storing duplicate data would corrupt all aggregation. Deduplication at the crawl layer is cleaner and prevents double-counting at every downstream layer.
**Date:** 2026-11-27

---

### D05 — Soft-fail disambiguation via re-query
**Choice:** When a search returns `200 OK, results:[], has_next:false` with no `total` field, re-query the same `(store, keyword, day, page)` up to 2 times. If any re-query returns results, classify as `soft_fail_resolved` and use the filled response. If all 3 attempts are empty, classify as `genuine_empty`.
**Alternatives:** Treat all empty 200s as genuine; use a heuristic (e.g. known-empty keywords).
**Why:** The mock returns soft fails randomly (4% of requests) and genuine empties deterministically (matcha powder in Pune). Re-querying is the only reliable disambiguation method — a genuine empty is seeded and reproducible; a soft fail is not. The brief says checks must "decide whether the data can be trusted."
**Date:** 2026-11-27

---

### D06 — Partial coverage on Nov 9 outage: mark `partial`, not failed
**Choice:** For `(S01/S02/S04/S05/S06, any keyword, 2026-11-09)`, page 1 is valid; pages 2–3 return 502. Store page 1 results, mark the triple as `partial`, show data with an asterisk on the dashboard.
**Alternatives:** Discard all data for affected cells; retry indefinitely.
**Why:** Page 1 represents 8 results (the full first screen — what `background.md` says matters most). Discarding it wastes real signal. Marking it `partial` satisfies the "never show untrusted data as zero" principle while communicating the data gap. The 502 is deterministic on this day; retrying is pointless.
**Date:** 2026-11-27

---

### D07 — Part 2 frontend: React + Vite + Tailwind over FastAPI + Jinja
**Choice:** React (Vite + Tailwind) for dashboard; FastAPI as the backend API layer.
**Alternatives:** Streamlit (faster to build); FastAPI + Jinja2 templates; plain HTML.
**Why:** Explicit stack choice confirmed by Yash. React gives a more credible product demo for a founding engineer hire. Streamlit noted as fallback if time-pressed on Day 3+.
**Date:** 2026-11-27

---

### D08 — LLM key: support both OpenAI and Anthropic, no default
**Choice:** Read `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` from the environment. The ask-box detects which is set and uses the appropriate client. If both are set, prefer OpenAI.
**Alternatives:** Hardcode one provider; require a `MODEL_PROVIDER` env var.
**Why:** Brief says "any AI model, read from an environment variable so we can run it with ours." Jai will test with his own key. No default means no surprise failures.
**Date:** 2026-11-27

---

### D09 — Part 1 pagination: crawl until an empty page
**Choice:** For each (locality, keyword), call `search_products` from `pageNumber` 0 upward until a page returns zero products and the page after it does too. Save every page, including the empty one. Safety cap: 30 pages.
**Alternatives:** A fixed 3 pages (the 2026-11-27 version of this decision, which assumed QuickShelf's 8-per-page layout).
**Why:** Validated 2026-11-28: MCP pages hold 10 rows, `pageNumber` starts at 0, and depth changes day to day (84 results for Koramangala `protein bar` on 11-28, 90 on 11-27), so a fixed page count either truncates or over-requests. The full list costs about 9 pages per search, roughly 270 search calls per crawl. Positions past about 20 carry little shelf value (background.md: positions 1–8 are the first screen) and the writeup says so, but they are cheap to collect and useful as data.
**Observed 2026-11-30 (first full crawl):** depth depends mostly on the keyword: 30 results (Koramangala `paneer`) to 130 (Whitefield `ice cream`), 300 search calls in all, 62 minutes. The cap counted the empty page, so the deepest search used 14 of the then 15 pages; the final review raised it to 30. A truncated search is marked `truncated` in coverage and in the CSV's `search_status`, never silently cut.
**Revised 2026-11-30 (final review):** three searches had short pages mid-list followed by full pages, so rows drop out after paging and a fully dropped page would come back empty mid-list. One look-ahead page past the first empty page rules that out, for about 30 calls a day. The 2026-11-30 crawl ran before this change.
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
| m03 | Per-request outcome logged (status_code, error_type, retry_count, fetched_at) | Required for coverage reports and for diagnosing partial coverage post-crawl |
| m04 | S10 (Baner) gets a per-request timeout of ~10s + lower concurrency slot | 30% chance of 8s stall; without a timeout, one slow request blocks a concurrency slot indefinitely |
| m05 | `moved` field in mock config is `null` — no store redirect logic needed currently | Decoded from _BLOB; no action required unless mock is updated |
