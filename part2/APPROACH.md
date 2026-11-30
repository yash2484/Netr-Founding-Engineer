# Part 2: Peakfuel QuickShelf Pipeline — Approach & Findings

## Approach

Part 2 builds a trust-aware competitive-search pipeline for the Peakfuel brand across 11 Bengaluru and Pune stores, 12 keywords, and 14 days of data from the QuickShelf mock. Unlike Part 1's one-shot Zepto crawl, this is a resumable system: crawl, store, check, analyze, serve.

**Architecture:**
1. **Resumable async crawler** (httpx + rate limiting): Skips already-fetched `(store, keyword, day, page)` tuples; respects Retry-After exactly; retries bounded; handles 3% random 500s, 429 rate limits, partial 502 outages (Nov 9), and malformed empties with re-query.
2. **SQLite storage**: Five tables (stores, keywords, crawl_attempts, search_results, stock_observations); raw response bytes retained in BLOBs for audit; measured at 1,181 bytes mean, 1,497 max per response.
3. **Quality checks**: Coverage taxonomy (complete, partial, soft_fail_resolved, genuine_empty, missing); never shows null as zero; organic and sponsored kept separate.
4. **FastAPI backend**: Text-to-SQL ask-box; generates SQL against aggregated analytics views; returns scope, coverage, formulas, and source-attempt references with every answer.
5. **React/Vite dashboard**: Five pages (Today, Visibility, Shelf moves, Stock, Data trust) behind a collapsible sidebar; Ask panel docks beside or overlays depending on screen width; `/` shortcut opens ask anywhere.

## Key Decisions

- **Text-to-SQL over RAG**: The ask-box uses a provider (Anthropic/OpenAI) only to parse intent; it then executes approved SQL against deterministic views and narrates with exact numbers. Numbers are auditable and accurate; every answer links to its SQL, parameters, and source-attempt IDs.
- **SQLite over distributed files**: Measured real response sizes (42 samples, ~6.6 MB projected at full 5,544 requests); SQLite BLOBs fit bounded local storage, keep attempt links portable, and simplify resume.
- **Partial vs. complete coverage**: Page 1 grants first-screen eligibility; full pagination grants full-search. A partial cell (page 1 + no later pages) can feed first-screen metrics while excluded from full-search. This matches the Nov 9 outage pattern exactly.

## Verification

- **Backend**: 129 pytest tests pass; Ruff lint and format pass; strict mypy pass. Full crawl (1,848 cells, 5,122 accepted pages, 5,643 attempts) replayed against unchanged database; checkpoint digest unchanged.
- **Frontend**: 23 Vitest + Testing Library tests pass (15 component, 8 helper); lint, typecheck, build all pass. Browser acceptance script verifies navigation, evidence pagination, focus, Nov 9 first-screen vs. full-search eligibility counts, Ask shortcut, responsive layout (390px bottom nav at phone width).
- **Ask-box**: Verified against Anthropic API (2026-11-30); semantic intent parsed, deterministic SQL generated, numerical results rendered with evidence links.

## Known Limitations

1. **Single crawler process**: The design targets one host, one crawler. At 40 stores by 150 keywords across four runs per day, it projects 24,000 cells and ~72,000 page requests daily. Postgres, distributed queues, and leases are deferred.
2. **No repair or backfill**: Unfinished work resumes from pending; malformed or partial cells are not automatically repaired. A cell's state is determined once and kept unless explicitly re-crawled.
3. **Deterministic mock only**: The ask-box was not tested against a live Zepto instance. It interprets intent deterministically and validates provider envelopes before SQL execution, so a refusal becomes a clarification and malformed responses don't become answers.

## Why This Approach Worked

The rubric demanded auditable evidence for every number. Text-to-SQL satisfies this by producing the exact SQL, parameters, and matched rows behind every answer. RAG over text chunks cannot guarantee numerical precision; a semantic retriever might surface the wrong chunk or hallucinate a number. By separating intent parsing (provider) from execution (deterministic SQL), we isolate the LLM to a well-defined gate where failures are caught early and don't corrupt the data layer.

SQLite's bounded measured footprint made it the right storage for a local take-home; a distributed queue would have added complexity without solving a real problem. Resume-on-restart came naturally once the database owned the state.
