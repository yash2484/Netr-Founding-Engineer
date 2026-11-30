# Task 3 frontend implementation

> **Update 2026-11-30: multi-page redesign.** The single long page described
> below was split into five hash-routed pages behind a collapsible sidebar, at
> the owner's request: a project manager reads this every morning, so the
> layout is built for scanning and clicking. The data contract and trust
> semantics below are unchanged. What changed:
>
> - **Pages.** Today (headline, KPIs with sparklines, four "check this morning"
>   cards), Visibility (per-channel trend charts, endpoint comparison, daily
>   table), Shelf moves (losses by channel, competitor slot-share bars), Stock
>   (state counts, store-by-day stockout heatmap that filters a paged table),
>   Data trust (cell states by day, state definitions, source queries,
>   formulas). Nav badges show losses, latest-day stockouts and partial or
>   missing cells.
> - **Ask.** A side panel reachable from every page (sidebar button or `/`).
>   It docks beside the report at 1280px and wider and overlays below that.
>   The last answer survives page changes. It still uses only the displayed
>   scope and stays disabled during pending or failed refreshes.
> - **Filters.** Date presets anchored to the last collected day, segmented
>   City and Depth controls, and checkbox popovers for stores (grouped by city,
>   alias marked) and keywords (with monthly searches) replace native
>   selects. City changes still clear incompatible stores.
> - **Headline** drops from 42–80px to 24–32px.
> - **Charts** fit the y-axis to the measured range (clamped to 0–100%) so a
>   two-point move is visible. Null days still break the line and are labelled
>   "no eligible data" or "undefined", never drawn as zero. Organic and
>   sponsored are separate small multiples, never one combined series.
> - **Mobile.** At 860px and below the sidebar becomes a bottom bar and the
>   scope controls fold behind one summary button.
>
> Code moved out of the single `App.tsx` into `routes.ts`, `analysis.ts` (pure
> helpers, unit-tested), `components/` and `pages/`. Tests: 15 component and
> 8 helper tests. `scripts/browser_acceptance.py` was rewritten for the new
> layout and passes against the live API.

Scope: `part2/frontend` and this report only. The page is a single Peakfuel
morning read built with React, Vite, TypeScript and Tailwind's Vite plugin. No
backend contract, crawler, root file, protected file, or Part 1 file was
changed. No commit, subagent, worktree, full crawl, provider key, or live model
call was used.

## Interface

The client uses the four routes already defined by `part2/API.md`:

- `GET /api/dashboard` loads the initial report and every changed scope.
- `GET /api/evidence` loads exact rows for a selected query reference in the
  shared evidence drawer. Query IDs and repeated `stores`/`keywords` params
  are preserved.
- `POST /api/ask` sends the visible question and effective UI filters. The UI
  renders `answered` and `clarification` distinctly, including returned intent,
  warnings and SQL evidence. HTTP errors remain visible as actionable errors;
  there is no frontend fallback answer.
- `GET /health` is proxied by Vite for local API liveness checks, but is not
  called by the page during initial rendering.

`vite.config.ts` proxies `/api` and `/health` to `http://127.0.0.1:8000` and
serves on `127.0.0.1:5173` with a strict port. The frontend reads no
environment secrets.

## Page behavior

The page uses a calm warm-neutral canvas with deep blue structure, teal measured
signal, and amber qualification states. The main hierarchy is a concise
deterministic headline, separate organic/sponsored metrics, a gap-preserving
organic trend rail, losses, stock, competitors, coverage, and the ask-box.

- Ratios use the API's `value`, `numerator`, and `denominator` directly.
- `null` ratios render as `unmeasured` or `undefined` when the API supplies a
  zero denominator; measured zero renders as `0.0%`.
- Partial, missing, empty, conflict, out-of-stock and unknown states use both
  text and color. Partial searches are described as first-screen evidence only.
- Trend gaps remain disconnected. The chart never interpolates missing days.
- Organic and sponsored metrics are rendered in separate sections and never
  combined.
- The evidence drawer exposes SQL, parameters, exact returned rows and the
  request snapshot's row count. It is reusable from dashboard references,
  losses, competitors and ask results. It freezes the source scope and query ID
  when opened, then follows the API's returned `next_offset` for subsequent
  pages. Changing filters cannot cause the drawer to query a different scope.
- Dashboard refreshes show a pending live-region and retain the old report only
  with an explicit error and "Showing saved scope" qualification. City changes
  clear selected stores that belong to another city.
- Losses and competitors show total counts and expand to all returned rows.
  Stock prioritizes out-of-stock, conflict and unknown states, then offers an
  explicit expand action for all product-day states.
- The ask result renders its effective scope, typed analytical result groups,
  coverage, source row counts, source-attempt counts and truncation warnings,
  along with its evidence pages. Each result renders exact visibility and
  comparison deltas, plus readable tables for every returned loss, stock and
  competitor record. Loss and competitor ratio labels use
  `comparison.matched_cells` as their eligibility context. If no comparison
  exists, the fallback context is zero and a null zero-denominator ratio is
  rendered `unmeasured`, never treated as a one-cell cohort.
- Ask always uses the last successfully displayed dashboard scope, including
  its dates, city, stores, keywords and depth. It is disabled while a filter
  refresh is pending or has failed, so an in-progress control selection cannot
  be combined with saved dashboard dates.
- All filters have labels. Tables use column headings and row headings. The
  evidence drawer has a named dialog, close control, Tab trap, Escape close and
  focus restoration.
- Ask submission and completion status are announced in a polite live region.
- The stylesheet includes a `prefers-reduced-motion: reduce` rule. The page has
  no content-gating animation.

## Tests

`src/App.test.tsx` uses faithful API-shaped fixtures and a network-level fetch
stub. It covers:

- meaningful initial loading and initialized-database error states;
- nullable ratios, eligible-but-zero-denominator `undefined`, measured zero,
  partial coverage and unknown stock;
- exact evidence drawer open/load behavior, returned-offset pagination,
  immutable source scope, Escape and focus restoration;
- warning live-region visibility, city/store conflict clearing and failed
  refresh status while retaining a clearly qualified saved scope;
- real ask-box POST behavior, typed visibility/comparison/loss/stock/competitor
  records, source counts, truncation, named controls and deterministic returned
  answer rendering;
- pending and failed refreshes preventing mixed-scope Ask submissions.
- matched versus unmatched comparison records preserving `undefined` versus
  `unmeasured` without fabricated eligibility.

There is no Playwright test in this task. The coordinator's real-source browser
acceptance is the appropriate place to verify layout, mobile wrapping, focus
order and the live API/database combination.

## Verification

Commands run from `part2/frontend` on 2026-11-30:

```powershell
npm install
npm test
npm run typecheck
npm run lint
npm run build
```

Observed results:

| Check | Result |
|---|---|
| `npm install` | 242 packages audited; 0 vulnerabilities |
| `npm test` | **1 test file, 10 tests passed** |
| `npm run typecheck` | **passed** |
| `npm run lint` | **passed** |
| `npm run build` | **passed**; Vite 8.4.0 output generated in `dist/` |

The available shell did not have the repository's optional `rtk` command, so
the commands above were run directly. Impeccable's setup also reported that
the repository has no `PRODUCT.md`; creating one was intentionally skipped
because the requested ownership scope permits only the frontend and this
report.

## Limits

The page has not been run against a live initialized SQLite database in this
session. It has not run the full crawler, a live OpenAI/Anthropic request, or a
real-source Playwright/browser acceptance pass. Those checks require the
coordinator's API/database environment and credentials, and the API contract
does not expose an attempt-detail route beyond the paginated `source_attempts`
evidence query. The UI therefore links to that exact evidence query rather than
inventing attempt payloads.
