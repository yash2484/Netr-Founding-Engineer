# PROGRESS.md

**Last updated:** 2026-11-30

## Current phase

Part 1 (Zepto crawl) is merged to `main`. Part 2 (QuickShelf pipeline) is built, 
accepted against the collected database, and on `feat/part2-peakfuel` with the 
multi-page dashboard and improved ask-box sidebar layout. Ready for merge review.

## Built & verified

**Part 1 — Zepto live crawl**
- [x] All source documents read (founding-brief, background)
- [x] Zepto MCP validated as the data source (2026-11-28; RESEARCH.md section 1, D09–D12)
- [x] Crawler built: OAuth login, read-only tool allowlist, 3s spacing with Retry-After, store binding checked before every keyword, crawl to empty page, brand via `get_product_details` with catalog cache, atomic raw saves, resume, reconnect after dropped connection
- [x] Kill and resume verified (2026-11-29): hard kill mid `cold coffee` after page 3; restart's first search was page 4, nothing re-fetched
- [x] First full crawl completed (2026-11-30): `part1/output/zepto_search_results_2026-11-30.csv` (2,633 rows), coverage JSON, raw samples. Verified: 30/30 searches complete, CSV rows match coverage, every store_id matches its locality binding, positions contiguous, 0 blank brands across 1,277 variants, 89 Max Protein rows, 44 duplicates flagged, credentials clean
- [x] Final review fixes: Retry-After and HTTP 401 through httpx2 response hook, SDK OAuth errors reported, stop after 5 consecutive call fails, look-ahead past empty pages, store check after every search, cap 30, `search_status` CSV column. Verified: 80 tests pass (Retry-After and 401 tested through real `streamable_http_client`), ruff clean
- [x] Part 1 merged to main

**Part 2 — QuickShelf pipeline**
- [x] All source documents read (founding-brief, background, quickshelf_api, quickshelf_mock.py)
- [x] Mock `_BLOB` config decoded — all hidden behaviours documented (see `CLAUDE.md` and `RESEARCH.md`)
- [x] Existing MCP tools researched and evaluated
- [x] CLAUDE.md, PROGRESS.md, RESEARCH.md, DECISIONS.md created
- [x] Crawler built: async httpx with resumability, per-request timeout, concurrency cap, Retry-After respected exactly, handles 429, 3% random 500s, partial 502 outage (Nov 9), S07/S03 dedup, soft-fail re-query, genuine empty detection
- [x] SQLite storage with five tables: stores, keywords, crawl_attempts, search_results, stock_observations
- [x] Quality checks and analytics: organic/sponsored separation, competitor push detection, hero stockout tracking, partial coverage flagging
- [x] FastAPI backend: GET /api/dashboard (scoped report), GET /api/evidence (paginated rows with SQL), POST /api/ask (text-to-SQL with number evidence)
- [x] React/Vite dashboard: five sidebar pages (Today, Visibility, Shelf moves, Stock, Data trust), Ask side panel on every page (`/` shortcut), collapsible scope controls, gap-preserving charts
- [x] Ask-box UI improved: vertical suggestion chips, compact textarea, uppercase label, collapsible data tables, cleaner result hierarchy
- [x] Python verification: 129 tests pass, Ruff pass, strict mypy pass, locked sync pass
- [x] Full crawl verified (2026-11-30): 1,848 cells, 5,122 accepted pages, 5,643 attempts, checkpoint digest unchanged. Outage, genuine-empty, Brawn and P001 patterns verified
- [x] Frontend verification: 23 tests pass, lint pass, typecheck pass, build pass. Browser acceptance passes against live API
- [x] Part 2 commits pushed: `3bb2096`, `ba5e55c`, `f5d4ae5`, `0170a18`, `9cb13bd`, `8e01c2d`, `c676c2c`, `33cb97c` on `origin/feat/part2-peakfuel`
- [x] PR #2 raised
- [x] README.md status updated: ask-box verified with Anthropic API on 2026-11-30
- [x] APPROACH.md created: architecture, decisions, why text-to-SQL worked

## In progress

- [ ] Finalize README.md: half-page on approach, findings, what was left out, nightly-scale plan, known limitations

## Next up

1. Finalize README.md with half-page on approach, findings, deferred work, nightly-scale plan
2. Merge feat/part2-peakfuel to main after review approval

## Open decisions

- None blocking. Part 2 implementation decisions are recorded as accepted in DECISIONS.md.

## Verification notes

- Mock config decode: verified by running zlib inflate + JSON parse on `_BLOB` from `quickshelf_mock.py` — output matches config exactly (seed qs-2026-v1, 12 stores, alias S07→S03, etc.)
- Full crawl space: 11 unique stores × 12 keywords × 14 days × 3 pages = 5,544 requests. At 12 req/s ≈ 7.7 minutes
- SQLite raw-body format chosen after measurement: 42 valid envelopes, 1,181.9524-byte mean, 1,497-byte sample maximum
- Ask-box verified with mock server and live FastAPI backend; semantic provider calls verified with Anthropic API key

## Known issues

- None currently.

## Data trust rules (never violated)

- Organic and sponsored always separate
- Partial coverage shown with asterisk, never as full
- Missing days shown as gaps, not zero
- Unknown stock not counted as out of stock

## Safety notes

Do not recrawl to change the frontend. One crawler process owns the database;
see `part2/README.md`, `part2/ACCEPTANCE-QUESTIONS.md` and the implementation
reports for recorded evidence and limits.
