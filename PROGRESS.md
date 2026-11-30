# PROGRESS.md

**Last updated:** 2026-11-30

## Current phase

Part 1 is merged to `main`. Part 2 is built, accepted against the collected
database, and on `feat/part2-peakfuel` with the multi-page dashboard. The
original 2026-11-27 planning snapshot below is retained for history.

## Built & verified

- [x] All source documents read (founding-brief, background, quickshelf_api, quickshelf_mock.py)
- [x] Mock `_BLOB` config decoded — all hidden behaviours documented (see `CLAUDE.md` and `RESEARCH.md`)
- [x] Existing MCP tools researched and evaluated (Zepto/Blinkit browser MCPs rejected; REA kept as discovery tool)
- [x] Understanding verified against source with citations
- [x] Decision log initialised (DECISIONS.md) — all entries [PROPOSED] awaiting Yash's acceptance
- [x] CLAUDE.md, PROGRESS.md, RESEARCH.md created
- [x] GitHub repo synced (yash-init.md current version, relevant-docs untouched)

## In progress

- [ ] Yash to review [PROPOSED] decisions in DECISIONS.md

## Next up

1. Zepto endpoint discovery (DevTools network capture; REA fallback)
2. Part 1 crawler script (location-setting, pagination, CSV output)
3. Part 1 verification (raw JSON saves, half-page writeup)
4. Part 2 project scaffolding (at spec phase, when layout is decided)
5. Part 2 crawler
6. Part 2 storage + checks
7. Part 2 dashboard (React + FastAPI)
8. Part 2 ask-box (text-to-SQL)
9. README (run instructions, choices, what was left out, nightly-scale plan, AI disagreements)

## Open decisions

- None blocking. Part 1 entries retain their historical proposal status; Part 2
  implementation decisions are recorded as accepted in DECISIONS.md.

## Verification notes

- Mock config decode: verified by running zlib inflate + JSON parse on `_BLOB` from `quickshelf_mock.py` — output matches config exactly (seed qs-2026-v1, 12 stores, alias S07→S03, etc.)
- Full crawl space: 11 unique stores × 12 keywords × 14 days × 3 pages = 5,544 requests. At 12 req/s ≈ 7.7 minutes.
- MCP evaluation: fetched and read README/source for Hardik500/quick-commerce-mcp, Saksham20/quickcommerce-mcp, proddnav/zepto-cafe-mcp, and zeptonow/mcp (noted as post-submission option).

## Known issues

- None currently.

## Part 2 delivery update (2026-11-30)

### Built and verified

- [x] Part 2 crawler, SQLite persistence, quality checks and analytics implemented.
- [x] Part 2 API and ask-box implemented with typed boundaries and approved SQL evidence.
- [x] Part 2 React/Vite/Tailwind morning dashboard implemented.
- [x] SQLite raw-body format chosen after measurement: 42 valid envelopes, 1,181.9524-byte mean, 1,497-byte sample maximum.
- [x] Python verification recorded: 129 tests passed, Ruff passed, strict mypy passed, locked sync passed.
- [x] Review corrections recorded for malformed empties, final-attempt replay, null-denominator losses, provider envelope/refusal handling, scope clearing and frontend evidence/trust states.
- [x] Full crawl finished after a forced interruption and restart. Verified 2026-11-30 by re-running `scripts/verify_acceptance.py` (SUMMARY PASS: 1,848 cells, 5,122 accepted pages, 5,643 attempts, checkpoint digest unchanged). Outage, genuine-empty, Brawn and P001 patterns pass; see `part2/ACCEPTANCE-QUESTIONS.md`.
- [x] Part 2 checkpoint pushed: commits `3bb2096`, `ba5e55c`, `f5d4ae5` on `origin/feat/part2-peakfuel`.
- [x] Dashboard redesigned into five sidebar pages (Today, Visibility, Shelf moves, Stock, Data trust) with an Ask side panel available on every page (`/` shortcut), clickable scope controls, gap-preserving charts and a smaller headline. Verified 2026-11-30: 23 frontend tests (15 component, 8 helper), lint, typecheck and build pass; `scripts/browser_acceptance.py --check-unavailable` passes against the live API (navigation, evidence pagination and focus, Nov 9 first-screen 132 vs full-search 77 eligible, Ask shortcut, collapse, 390px bottom nav with no overflow, no page errors).

### Not verified

- [ ] Live OpenAI/Anthropic semantic calls. No provider keys were read. Ask was verified only with an injected intent provider and the no-provider error path.

Do not recrawl to change the frontend. One crawler process owns the database;
see `part2/README.md`, `part2/ACCEPTANCE-QUESTIONS.md` and the implementation
reports for recorded evidence and limits.
