# PROGRESS.md

**Last updated:** 2026-11-30

## Current phase

Part 1 (Zepto crawl): crawler built, first full crawl exported, final whole-branch review done and its findings fixed on `feat/part1-mcp-crawler`.
Part 2 (QuickShelf): tracked on its own branch.

## Built & verified

- [x] All source documents read (founding-brief, background, quickshelf_api, quickshelf_mock.py)
- [x] Mock `_BLOB` config decoded — all hidden behaviours documented (see `CLAUDE.md` and `RESEARCH.md`)
- [x] Existing MCP tools researched and evaluated (Zepto/Blinkit browser MCPs rejected; REA kept as discovery tool)
- [x] Understanding verified against source with citations
- [x] Decision log initialised (DECISIONS.md)
- [x] CLAUDE.md, PROGRESS.md, RESEARCH.md created
- [x] Zepto MCP validated as the Part 1 data source (2026-11-28; RESEARCH.md section 1, D09–D12)
- [x] Part 1 crawler `part1/` (zepto-crawl): OAuth login, read-only tool allowlist, 3 s spacing with Retry-After, store binding checked before every keyword, crawl to the empty page, brand via `get_product_details` with a catalog cache, atomic raw saves, resume, reconnect after a dropped connection. Verified: 69 tests pass, ruff clean.
- [x] Kill and resume on the live server (2026-11-29): hard kill mid `cold coffee` after page 3; the restart's first search was page 4, nothing re-fetched.
- [x] First full crawl, 2026-11-30: `part1/output/zepto_search_results_2026-11-30.csv` (2,633 rows), `coverage_2026-11-30.json`, `raw_samples/2026-11-30/`. Verified by script against the files: 30/30 searches complete, CSV rows equal coverage rows, every `store_id` matches its locality's binding, positions contiguous in every search, 0 blank brands across 1,277 variants, 89 Max Protein rows, 44 duplicate rows flagged, credential-pattern scan clean.
- [x] Final review fixes (2026-11-30): Retry-After and HTTP 401 read through an httpx2 response hook (mcp 2.3.0 hides them), SDK OAuth errors reported as login problems, stop after 5 calls in a row fail, look-ahead past an empty page, store check after every search, cap 30, `search_status` CSV column, coverage caveats. Verified: 80 tests pass (Retry-After and 401 tested through the real `streamable_http_client` over a mock transport), ruff clean; 11-30 CSV re-exported and identical apart from the new column.

## In progress

- [ ] Yash: storefront spot-check of sponsored slots and duplicates (D11): Yelahanka `chips` (positions 8, 10 and 26 repeat 2, 6 and 9), Koramangala `peanut butter` (10 repeats 6, 58 repeats 4)

## Next up

1. Part 1 half-page writeup and README disclosure of the MCP as the data source (Yash's other session)
2. Part 2 crawler, storage + checks, dashboard (React + FastAPI), ask-box (text-to-SQL)
3. README (run instructions, choices, what was left out, nightly-scale plan, AI disagreements)

## Open decisions

- D01 (Part 1 data source) to be rewritten by Yash in another session to match D09–D12.

## Verification notes

- Mock config decode: verified by running zlib inflate + JSON parse on `_BLOB` from `quickshelf_mock.py` — output matches config exactly (seed qs-2026-v1, 12 stores, alias S07→S03, etc.)
- Full crawl space: 11 unique stores × 12 keywords × 14 days × 3 pages = 5,544 requests. At 12 req/s ≈ 7.7 minutes.
- MCP evaluation: fetched and read README/source for Hardik500/quick-commerce-mcp, Saksham20/quickcommerce-mcp, proddnav/zepto-cafe-mcp, and zeptonow/mcp (noted as post-submission option).
- Part 1 full crawl 2026-11-30: 300 search calls, 03:58–05:00 UTC, exit 0. Depth 30–130 results per search (D09).

## Known issues

- `isAd` was false on all 2,633 rows. Whether Zepto marks sponsored slots through the MCP at all is unverified until the storefront spot-check.
- Out-of-stock products appear to be omitted from MCP search results (0 `in_stock = no` rows), so the CSV cannot show stockouts directly.
- The 2026-11-30 crawl predates the look-ahead and the after-search store check, so its coverage shows `end_store_check_ok: null`. The next crawl runs both.
