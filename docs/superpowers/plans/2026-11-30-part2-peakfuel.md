# Peakfuel Part 2 implementation plan

Approved in chat on 2026-11-30, including the owner's scope corrections.

## Binding scope

Independent `part2/`: Python/httpx crawler, SQLite, trust checks, FastAPI,
React/Vite/Tailwind morning dashboard, semantic intent plus approved SQL ask-box.
No Part 1 imports, credentials, outputs, or MCP calls. Founder files and protected
notes stay untouched. Preserve pre-existing working-tree changes. Work in the
user-requested branch `feat/part2-peakfuel` in the current checkout.

Every canonical store/keyword/day cell must have an explicit coverage state.
There is no complete-cell count acceptance target: random failures are real.
Missing data never becomes zero. Organic and sponsored metrics remain separate.
First-screen eligibility is independent of full-search eligibility. A malformed
empty without `total` is never a genuine empty, regardless of repetitions.

## Task 1: acquisition, persistence, trust, analytics

Create `part2/pyproject.toml`, `src/peakfuel/{db,crawl,quality,analytics}` and
deterministic tests. Use a small explicit schema: run/catalog metadata, cells,
pages, attempts, placements. Keep source evidence linked to accepted pages.
Measure response size before choosing SQLite bodies versus digest-addressed
files; implement only the chosen approach. Canonicalize S07 to S03 while keeping
alias metadata. Persist attempts and page progress, restart unfinished work,
and enforce unique normalized positions transactionally. Single crawler only;
leases, repair passes and dataset hashes are stretch work.

Bound concurrency, isolate S10, pace all source endpoints, honor global
Retry-After, bound retries, and distinguish permanent failures from exhausted
transients. Validate source identity, types, positions, totals and pagination.
Create all 1,848 expected cells for the full scope. Compare matched eligible
cohorts, weight with keyword volume, keep stock observation provenance.

Tests first: crash/resume, atomic ingestion, duplicate prevention, rate limit,
timeouts, alias dedup, malformed empties, genuine empty, partial first-screen,
channel separation, weighting, comparisons and stock conflicts.

## Task 2: API and ask-box

Expose only `/api/dashboard`, `/api/evidence`, `/api/ask`, `/health`.
Typed responses include nulls, scope, numerator/denominator, coverage, query and
parameters. Use the same analytics for page and chat. Resolve dates relative to
the selected dataset day. Support visibility/presence, losses, stock,
competition, coverage, and explanation intents through approved parameterized
SQL. Validate model output. Render numerical claims deterministically.
Support OPENAI_API_KEY and ANTHROPIC_API_KEY; explicit provider if both set,
explicit model, no silent fallback, no browser secrets. Deterministic provider
tests are core; live dual-provider testing is stretch and requires credentials.

## Task 3: frontend

Build one morning page with scope filters, a concise change message, separate
channel metrics and trends, losses, stock and competitor evidence, coverage,
and ask-box. Reuse one evidence panel. Distinguish true zero, missing and partial
states using text as well as color; preserve chart gaps. Browser tests exercise
filters, evidence, null/partial states, and ask behavior.

## Task 4: acceptance and delivery

Start the unchanged mock, interrupt a full crawler subprocess after saved pages,
restart it against the same DB, and verify preserved page identities/no duplicate
rows. All expected cells must have explicit final states and failure reasons.
Check deterministic outage, empty, sponsored ownership and stockout patterns from
actual evidence. Start API/UI and verify the workflow and several questions.
Use small fixtures for most tests; full crawl is one E2E check. Document exact
commands, measured sizes, real results and limitations. No claims of live model
success without a live call. Review and fix findings before completion.

## Scale and deferred work

24,000 cells/day, up to 72,000 requests/day for 40×150×4. Document scheduling,
shared rate coordination, queueing, retention, recovery, observability, eventual
Postgres migration and incremental metrics. Do not build distributed infra,
leases, repair CLI, revision hashes or metric materialization initially.

## Skill routing and review

Execution: executing-plans/subagent-driven-development, testing: TDD and Python
testing patterns, API: fastapi, UI: frontend-design/impeccable/react-testing,
ask: llm-evaluation, browser: webapp-testing, completion: verification and review.
Use specialized implementers sequentially after interfaces exist; independent
read-only review is allowed. Harness has no model-selection argument for tasks.
No automatic commits: the tool contract requires explicit user commit requests.

## Preflight

| Tasks/interfaces | Check |
|---|---|
| 1 internally | Schema persists progress and raw references atomically; status counts aren't success targets |
| 1 → 2 | Analytics service is sole owner of formulas and eligibility |
| 2 → 3 | Frontend uses the actual API response contract; no invented metrics |
| 1–3 → 4 | Acceptance verifies real artifacts; no mocked full-crawl success |
| 2 internally | LLM interprets intent; deterministic code supplies numbers |
| 3 internally | Partial full searches can retain first-screen eligibility |
| 4 internally | Unresolved random failures allowed, recorded and shown |

## Execution ledger

- Branch created from b126eb7; pre-existing modified/untracked Part 1 files retained.
- RTK unavailable; use context-mode to capture and summarize command output.
- Task 1 complete: 46 tests, Ruff and strict mypy passed (implementer report).
- Task 1 review found final-attempt response replay and valid-empty loss gaps;
  fixed with regressions, scoped independent re-review approved both.
- Measured raw response mean 1,181.95 bytes across 42 source-derived envelopes;
  chose SQLite BLOBs (~6.6MB projected baseline). See part2/IMPLEMENTATION.md.
- Task 2 complete: 129 tests, Ruff and strict mypy passed (implementer report).
- Task 2 review found inability to clear inherited filters and Anthropic refusal
  error mapping; fixed with 20 regressions, scoped independent re-review approved.
- Task 3 pending. No commits created. Live model calls remain unverified.
