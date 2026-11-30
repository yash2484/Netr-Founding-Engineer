# Part 2 context

## Domain

Peakfuel tracks search visibility and product observations from the QuickShelf
mock. A canonical cell is one canonical store, keyword and inclusive dataset
day. S07 is an alias of S03. The catalog retains the alias metadata, while
acquisition creates cells only for canonical stores.

First-screen eligibility means accepted page 1 evidence. Full-search eligibility
means all required pages passed validation. The two depths answer different
questions. A partial cell can support first-screen metrics and remain excluded
from full-search metrics.

## Trust vocabulary

`missing` means no accepted page 1 evidence exists. `partial` means page 1 is
accepted but later required pages are not. `complete` means all required pages
are accepted with consistent totals. `soft_fail_resolved` means a malformed
empty recovered within the bounded retry budget. `genuine_empty` requires a
validated `total: 0`. An empty response without `total` remains unmeasured and
never becomes a genuine empty through repetition.

Missing is not zero. Unknown stock is not out of stock. A measured empty has
zero presence but an undefined slot share because there are no observed channel
slots. Null trend values preserve missing date coverage.

## Metric vocabulary

Organic and sponsored visibility stay separate. Slot share and presence use
`monthly_searches` as the keyword weight and expose numerator and denominator.
Endpoint comparisons match eligible store/keyword cohorts at the selected start
and end dates. They describe observed endpoint differences, not weekly averages,
onset or cause.

The API and ask-box share Analytics as the only formula owner. The model selects
a semantic intent. Deterministic code selects approved SQL, computes metrics and
renders numerical claims. Evidence includes SQL, parameters, rows and source
attempt IDs. Raw response bodies remain in SQLite and are not returned by the
API.

## Operational boundaries

One crawler process owns a database. It uses bounded retries, a global pacer and
Retry-After cooldown. It resumes accepted page identities and preserves raw
attempts. There is no parallel crawler mode, lease system, repair pass or
automatic exhausted-page reset.

The current local target is the supplied mock on `127.0.0.1:8765`. The default
runtime database path is `part2/data/peakfuel.sqlite3`; `part2/data/` is ignored
and must be created after a fresh clone.

Provider configuration uses `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`, an explicit
`PEAKFUEL_MODEL`, and `PEAKFUEL_PROVIDER` when both keys are present. The API
does not load dotenv files or use frontend secrets. Live model behavior remains
unverified in this delivery.

## Scale decision

Measured valid response envelopes averaged 1,181.9524 bytes across 42 samples,
with a 1,497-byte sample maximum. That measurement supports SQLite BLOB storage
for the bounded local source and keeps source links portable. The measured
baseline projection is about 6.6 MB of raw bodies for 5,544 requests, excluding
indexes and WAL.

The later deployment shape is 24,000 cells and up to 72,000 requests per day on
one host. Retention, shared rate coordination, recovery, observability and a
later Postgres migration need explicit operational decisions when that scale is
real.
