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

### D09 — Part 1 pagination: up to 3 pages (~24 results per search)
**Choice:** Paginate up to 3 pages per keyword × address combination (~24 results at 8 per page).
**Why:** Beyond position ~24, product placement significance drops sharply (confirmed with Yash). The brief awards plus points for handling pagination correctly; 3 pages is the natural maximum. Consistent with how Zepto typically serves results.
**Date:** 2026-11-27

---

## Minor Decision Log

| # | Decision | Rationale |
|---|---|---|
| m01 | Search-volume-weighted aggregates use `monthly_searches` from `/v1/keywords` | Required by background.md; ensures "protein bar" (92k) counts proportionally more than "matcha powder" (2.4k) |
| m02 | Organic and sponsored visibility tracked in separate columns/views, never combined | background.md explicit: "keep the two apart; a single combined number hides the difference" |
| m03 | Per-request outcome logged (status_code, error_type, retry_count, fetched_at) | Required for coverage reports and for diagnosing partial coverage post-crawl |
| m04 | S10 (Baner) gets a per-request timeout of ~10s + lower concurrency slot | 30% chance of 8s stall; without a timeout, one slow request blocks a concurrency slot indefinitely |
| m05 | `moved` field in mock config is `null` — no store redirect logic needed currently | Decoded from _BLOB; no action required unless mock is updated |
