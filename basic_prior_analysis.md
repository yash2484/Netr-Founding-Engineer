# Netr Founding Engineer Take-home: Scope and Build Plan

Four days. Two parts. Part 1 is a real crawl against Zepto; Part 2 is an end-to-end pipeline against a mock platform (`quickshelf_mock.py`) that deliberately misbehaves.

## What the assignment is really testing

- **Part 1 (Zepto, real):** Can you reverse a real platform's private API and run a production-grade crawl? The CSV is table stakes. The half-page writeup on what broke (rate limits, bot checks, location setting, what you could *not* get) is the real signal.
- **Part 2 (QuickShelf mock, end-to-end):** Can you build a trustworthy data product on top of a source that lies to you? Crawler, storage, checks, dashboard, ask-box. Both the brief and BACKGROUND.md hammer one idea: a number you cannot trust is worse than no number. The whole exercise tests whether your pipeline knows what it does not know.

## The traps the mock plants (Part 2)

The mock is adversarial by design. Your checks have to *discover* these, not hardcode them, but knowing them defines what "correct" looks like.

| Behaviour | Where it fires | What it tests |
|---|---|---|
| Rate limit | 12 req/s, burst 12, returns `429 + Retry-After` | Backoff that respects `Retry-After`, not a blind sleep |
| Slow store | S10 (Baner, Pune), 30% chance of 8s stall | Timeouts and concurrency that does not block on one store |
| Hard outage | Nov 9, stores S01/S02/S04/S05/S06, `page > 1` returns 502 | Page 1 succeeds, pages 2 and 3 fail, so the SERP is partial. Must not report truncated data as complete |
| Random 500 | 3% of requests | Transient, retryable |
| Soft failure | 4% of requests return `200 OK, results:[], has_next:false` | Looks identical to a real empty result. The core trap |
| Real empty | `matcha powder` in Pune is genuinely `total:0` | Your check must tell this apart from the soft failure |
| Duplicate store | S07 is an alias of S03 (identical lat/lng) | Dedup, or you double-count a store |
| Competitor push | From Nov 11, in Bengaluru, on `protein bar` + `energy bar`: the Brawn brand takes sponsored slots 1 and 5 and pushes Peakfuel down | The headline business story |
| Hero stockout | Peakfuel protein bar out of stock in S04 and S05 from Nov 11 | "Check stock before blaming competition" |

**Soft-failure detection has a clean solution:** real empties are deterministic (seeded), soft failures are random. Re-query an empty result once or twice; if it stays empty it is real, if it fills it was a lie. That one decision is half the "checks" grade.

**The insight that ties it together:** on the biggest keyword (`protein bar`, 92k searches/mo), Peakfuel's first-screen share drops on Nov 11 from two causes at once, Brawn's ad push *and* Peakfuel's own stockout in two stores. A dashboard that just says "we lost visibility" fails. One that separates competitor-driven loss from stock-driven loss, weighted by search volume, is what they want. This needs to land in both the page and the ask-box.

## What to build

### Part 1 (Zepto)

- Code that finds Zepto's search endpoint (DevTools, network tab, the XHR behind search), sets the delivery location for the 3 addresses (the hard part; usually a lat/lng or location-id in a header, cookie, or payload, not the visible UI), loops the 10 keywords, paginates.
- CSV columns: `locality, keyword, position, product, brand, sponsored, price, in_stock, units_available, store_id, crawled_at`.
- A few saved raw JSON responses.
- Half-page: endpoint discovery, how location was set, rate-limit and retry handling, bot checks hit, and an honest note on anything you could not get and why.

### Part 2 (QuickShelf mock), each piece feeding the next

1. **Crawler.** Resumable (kill and restart must continue), respects rate limits, retries, records a per-request outcome.
2. **Storage.** SQLite is the right call. One raw table (every fetched page, with status and `fetched_at`) plus derived views. Resumability means querying what is already stored.
3. **Checks.** A coverage report per store x keyword x day: complete, partial (Nov 9), soft-failed, or genuinely empty. Dedup S07 into S03. Output what was and was not measured.
4. **The page.** One screen: visibility trend (organic vs sponsored, kept separate), weighted by search volume; where ground was lost; stock alerts; competitor movement. Flag or grey out untrusted cells. Never show them as zero.
5. **Ask-box.** Reads from the checked data; reads the model key from an environment variable. To prove answers are right, have it answer from SQL and aggregates you compute, not from the model's own arithmetic, and show the numbers behind each answer.

## Reference: the mock's layout

- 12 stores: 7 in Bengaluru (S01 to S07, where S07 duplicates S03), 5 in Pune (S08 to S12).
- 12 keywords, each with a monthly search volume; `protein bar` at 92k is the largest.
- 14 days: 2026-11-01 to 2026-11-14.
- Full crawl space: 12 x 12 x 14 = 2016 searches, up to 3 pages each, so up to ~6000 requests. At 12 req/s that is 8+ minutes minimum, which is why resumability matters.
