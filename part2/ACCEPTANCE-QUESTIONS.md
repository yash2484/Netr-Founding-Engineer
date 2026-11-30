# Acceptance Questions

Run these from `part2` after the coordinator has produced
`data/peakfuel.sqlite3` and the API/UI are running:

```powershell
uv run python scripts/verify_acceptance.py --checkpoint-attempt 472 --checkpoint-count 435 --checkpoint-digest e40ee8094d102331f5345475efe7fe5d437262680e83deb26c42d163ee0248e5
python scripts/browser_acceptance.py --check-unavailable --screenshots-dir data/ui
```

The SQLite verifier is read-only. It checks explicit final cell statuses,
page state, placement uniqueness, alias exclusion, documented deterministic
patterns, five API ask questions through an injected `FixedProvider`, exact
analytics equality, and every returned SQL evidence page against SQLite.
The checkpoint options validate the accepted-page subset whose attempt ID is at
most 472; they do not assert current random retry totals.

## Database Acceptance Questions

- Are all 1,848 store/keyword/day cells accounted for by a known final status?
- Are any pages still `pending` or `running`? Are accepted placements unique by cell and position?
- Is S07 absent from cells and placement joins, and do partial/missing cells carry reasons?
- Does the Nov 9 outage show 55 partial cells while the five affected matcha cells retain complete page-one evidence?
- Are all 70 Pune `matcha powder` cells measured as `genuine_empty`?
- Are Brawn's observed Bengaluru sponsored rows confined to positions 1 and 5 for the two documented keywords from Nov 11 onward?
- Are the 16 target P001 stockout rows in S04/S05 from Nov 11 onward?

## Actual SQLite Output

Command:

```text
uv run python scripts/verify_acceptance.py --checkpoint-attempt 472 --checkpoint-count 435 --checkpoint-digest e40ee8094d102331f5345475efe7fe5d437262680e83deb26c42d163ee0248e5
```

Result: `SUMMARY PASS`.

```text
cells: 1848
statuses: complete=1548, genuine_empty=70, partial=57, soft_fail_resolved=173
pages: accepted=5122, exhausted=57, pending/running=0
placements: unique by cell/position
alias: S07 absent from cells and placements
Nov 9: 55 partial; affected outage cells=55; affected matcha page-one complete=5
Pune matcha: 70 genuine_empty
Brawn: 96 sponsored position-1/5 rows; invalid rows=0
P001 target stockout: 16 rows; all P001 stockouts in database=35
checkpoint: count=435; digest=e40ee8094d102331f5345475efe7fe5d437262680e83deb26c42d163ee0248e5
attempts=5643
```

The extra 19 P001 out-of-stock observations are outside the documented hero
cohort and are reported rather than silently treated as part of that pattern.
The 96 Brawn and 16 target stockout values are measured observations from this
database; random retry totals are not acceptance targets.

## Ask-Box Questions

The verifier sends these actual questions through `create_app` with a valid,
deterministic injected `QuestionIntent`; this is an interpretation fixture,
not a live LLM call:

- visibility for Bengaluru `protein bar`, Nov 8–14, first screen
- losses for the same scope
- stock for the same scope
- competitor movement for the same scope
- coverage for Bengaluru on Nov 9

All five returned HTTP 200 and `answered`. Every result matched the dashboard
analytics for its returned scope. Each returned evidence page was re-run from
its SQL and parameters and matched its attached rows exactly. Observed result
sizes were 6 loss rows, 1,848 stock rows, and 8 competitor rows before the API's
bounded response presentation. No provider key was read or used.

## Browser Acceptance

The script was rewritten on 2026-11-30 for the multi-page dashboard (sidebar
pages, Ask side panel). The run below is against that UI.

Command:

```text
python scripts/browser_acceptance.py --check-unavailable --screenshots-dir data/ui
```

Result: `SUMMARY PASS browser acceptance`.

Observed passes:

- The headline and the "Report pages" navigation loaded.
- All five sidebar pages loaded at their `#/` hashes and marked the current link.
- Data trust evidence loaded its first page, requested `offset=100` for the
  next page, and Escape closed the drawer and returned focus to the Evidence
  control.
- Nov 9 kept 132 first-screen eligible cells and 77 full-search eligible cells.
  The 55 partial outage cells count for first-screen metrics only.
- `/` opened the Ask panel with the question focused, and the no-provider
  path rendered an actionable error.
- The sidebar collapsed to 68px.
- At 390px the navigation docked at the bottom and no page had horizontal
  overflow.
- No browser page errors were observed.

## Limitations

- These checks validate the local collected artifact and a running UI only.
- They do not recrawl, start services, call an LLM, or prove upstream source authenticity.
- `--check-unavailable` assumes the running API has no configured provider; the script does not inspect environment variables.
- Browser screenshots are only written when `--screenshots-dir` is supplied.
