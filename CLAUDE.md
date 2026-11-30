# CLAUDE.md — Netr Founding Engineer Take-home

## Authority hierarchy

- `relevant-docs/founding-brief.md` — the brief. This wins on any ambiguity.
- `relevant-docs/background.md` — domain context from the founder.
- `relevant-docs/quickshelf_api.md` — Part 2 API spec.
- `relevant-docs/quickshelf_mock.py` — Part 2 mock server (source of truth for behaviour).
- `DECISIONS.md` — impactful decisions already made. Check before proposing alternatives.
- `PROGRESS.md` — current phase and what's done.
- `RESEARCH.md` — findings from tool/API discovery. Check before re-searching.
- `yash-init.md` — owner's braindump. Do not edit unless explicitly asked.
- `basic_prior_analysis.md` — rough prior analysis. Verify claims against source before relying on them.

## Project

Two independent deliverables:

**Part 1 — Zepto live crawl**
- Reverse-engineer Zepto's internal search API (not browser automation)
- 3 Bengaluru addresses × 10 keywords, every page until an empty one (10 per page, 30–130 results per search depending on the keyword; see D09)
- Output: CSV + raw JSON responses + half-page writeup
- Key challenge: setting delivery location programmatically (lat/lng or serviceability_id in header/cookie/payload)

**Part 2 — QuickShelf pipeline**
- Crawler → SQLite storage → data quality checks → React + FastAPI dashboard → AI ask-box
- Mock server: `python relevant-docs/quickshelf_mock.py` (runs on http://127.0.0.1:8765)
- Target brand: Peakfuel

## Stack

| Layer | Choice | Reason |
|---|---|---|
| Part 1 crawler | Python + httpx/aiohttp | Direct HTTP, async, easy session management |
| Part 2 crawler | Python + asyncio + httpx | Resumable, respects Retry-After, per-request logging |
| Storage | SQLite | Zero infra, survives kill-restart, queryable |
| Backend | FastAPI | Explicit stack choice, async, clean APIs |
| Frontend | React (Vite + Tailwind) | Explicit stack choice |
| Ask-box LLM | OpenAI or Anthropic, user-supplied key | Both supported; read from env var |

## QuickShelf mock — known behaviour

Decoded from `_BLOB` in `quickshelf_mock.py`. Do not re-decode; use these facts directly.

- **Stores:** S01–S12. 7 Bengaluru (S01–S07), 5 Pune (S08–S12).
- **S07 is an alias of S03.** Same lat/lng (12.9784, 77.6408), same SERP. Dedup at ingest.
- **S10 (Baner, Pune):** 30% chance of 8-second stall. Use per-request timeout + concurrency limit.
- **Bad day:** 2026-11-09, stores S01/S02/S04/S05/S06 — pages 2 and 3 return 502. Page 1 succeeds. Must mark as `partial`, not complete or failed.
- **Competitor push:** From 2026-11-11, Brawn takes sponsored slots 1 and 5 on `protein bar` and `energy bar` in Bengaluru.
- **Hero stockout:** Peakfuel protein bar goes OOS in S04 (Whitefield) and S05 (Jayanagar) from 2026-11-11.
- **Genuine empty:** `matcha powder` in Pune is deterministically empty (not a soft fail).
- **Soft fail:** 4% of requests return `200 OK, results:[], has_next:false` with no `total` field. Distinguish from genuine empty by re-querying 2×.
- **Random 500:** 3% of requests. Transient, retryable.
- **Rate limit:** 12 req/s, burst 12. Returns 429 with `Retry-After` header. Respect it exactly.
- **Full crawl space:** 11 unique stores × 12 keywords × 14 days × 3 pages = 5,544 requests. At 12 req/s ≈ 7.7 minutes.

## Coverage status taxonomy

Every `(store, keyword, day)` triple gets one of:
- `complete` — all pages fetched, `total` field present, results match
- `partial` — page 1 fetched, pages 2+ returned 502 (Nov 9 outage). Show data with asterisk, never as full.
- `soft_fail_resolved` — empty 200 that filled on re-query. Treated as valid after retry.
- `genuine_empty` — empty after 3 queries. Only valid known case: matcha powder in Pune.
- `missing` — not fetched yet or errored out. Show as unmeasured, never as zero.

## Ask-box architecture decision

**Text-to-SQL over RAG.** The ask-box generates SQL against pre-defined aggregated views, runs it, and narrates the result with the numbers shown. Each answer includes the source numbers. This satisfies "show us how you know its answers are right" directly — the SQL is auditable and the numbers are exact. Pure RAG over text chunks cannot guarantee numerical precision on aggregations.

## Conventions

- Never show untrusted/partial data as zero. Flag it visibly.
- Organic and sponsored visibility are always kept separate (never combined).
- Any search-volume-weighted aggregate uses the keyword `monthly_searches` values from `/v1/keywords`.
- Resumability means querying the DB for already-fetched `(store, keyword, day, page)` before dispatching — not writing to a queue file.
- Part 1 and Part 2 are independent. Do not wire Zepto data into the Part 2 pipeline.
- Model key read from environment: `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`. Support both; no hardcoded default.

## Do not touch

- `yash-init.md` — owner's braindump, do not edit.
- `relevant-docs/` — provided by founder, do not edit.
- `basic_prior_analysis.md` — prior chat output, do not edit.
