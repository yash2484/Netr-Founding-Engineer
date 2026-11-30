# Part 2 acceptance record

This file keeps the forced-interruption checkpoint as it was recorded. The
"pending" wording below describes that moment. Final statuses, the
deterministic patterns and the browser run are in `ACCEPTANCE-QUESTIONS.md`.

## Full-source interruption checkpoint (2026-11-30)

Started the unchanged mock on 127.0.0.1:8765 and the production CLI against
`data/peakfuel.sqlite3` for November 1–14, rate 10, concurrency 4. Forced the
PTY process tree to terminate during acquisition; confirmed no crawler Python
process remained. This is a forced termination, not a graceful completion
(the PTY wrapper reported exit 0 after kill).

Persisted checkpoint after termination:

- 1,848 expected canonical cells.
- 435 accepted pages; maximum accepted attempt ID 472.
- 472 started attempts, including one unfinished attempt.
- 1 exhausted page, 1 running page, 1,694 pending pages.
- SHA-256 of JSON-encoded sorted `(cell_id,page,attempt_id)` accepted tuples:
  `e40ee8094d102331f5345475efe7fe5d437262680e83deb26c42d163ee0248e5`.

Verification pending: restart, preserve those accepted links, account for final
statuses, inspect deterministic patterns and browser workflow.
