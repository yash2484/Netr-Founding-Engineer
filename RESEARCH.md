# RESEARCH.md

Research findings from pre-implementation discovery. This document is a supplement for the founder — it captures what was found, what was evaluated, and what it means for the build.

---

## 1. Zepto / Blinkit MCP landscape

### Tools evaluated

| Repo | Stars | Approach | Verdict |
|---|---|---|---|
| [Hardik500/quick-commerce-mcp](https://github.com/Hardik500/quick-commerce-mcp) | 6 | Playwright (browser automation) — drives a real Chrome window | Rejected |
| [Saksham20/quickcommerce-mcp](https://github.com/Saksham20/quickcommerce-mcp) | 0 | Playwright (browser automation) | Rejected |
| [proddnav/zepto-cafe-mcp](https://github.com/proddnav/zepto-cafe-mcp) | 16 | Zepto Cafe (food delivery), not grocery/search | Irrelevant |
| [zeptonow/mcp](https://github.com/zeptonow/mcp) | — | Zepto's official MCP | Post-submission option only |

**Why all browser-automation MCPs are rejected for Part 1:**

The brief is explicit: "Don't just drive a real browser. Find the endpoints the platform itself calls, and call them directly." All three browser-automation tools violate this. `quick-commerce-mcp`'s README even states: "It does not call private app APIs." That is precisely what Part 1 requires.

Additionally, none of these tools support:
- Programmatic location-setting (they rely on interactive login + manual address selection)
- Looping 10 keywords × 3 addresses systematically
- Producing the required CSV columns

**The official Zepto MCP (`zeptonow/mcp`):**

Noted as a post-submission bonus to present to Jai — it shows awareness of the ecosystem. Not used for the actual deliverable because it still abstracts away the endpoint reverse-engineering that Part 1 is testing.

---

## 2. Part 1 — Zepto API reverse engineering approach

**Problem:** Zepto serves results from internal XHR endpoints, not a public API. Location must be set programmatically for 3 Bengaluru addresses.

**Discovery plan:**
1. Open Chrome DevTools → Network tab → filter XHR/Fetch on `zepto.in`
2. Perform a manual search for one keyword while logged in
3. Identify the search endpoint (likely something like `/api/v2/search` or `/api/v3/products/search`)
4. Identify the location-setting mechanism (typically one of):
   - A `serviceability_id` or `store_id` passed in the request body or URL param
   - A lat/lng pair in a header (e.g. `X-Latitude`, `X-Longitude`)
   - A session cookie or `address_id` from a prior `/addresses` or `/serviceability` call
5. Capture the full set of required headers (session token, app version, device fingerprint, etc.)
6. Replicate in Python with `httpx`

**REA as fallback:** If Zepto obfuscates the calls (unusual for a web app but possible), use REA's `capture_browser_scenario` or `inspect_web_page` against `zepto.in` via CDP to intercept network requests at a lower level.

**Known challenges (from brief plus-points, in order of likelihood):**
- **Location setting** — the hard part. Zepto likely requires resolving a pincode or address to an internal store/serviceability ID before the search endpoint will return location-specific results.
- **Session/auth** — needs a valid login session (phone OTP). Cookie or Bearer token must be captured and reused.
- **Bot checks** — Zepto may fingerprint headers. Mimicking a real browser's UA, sec-fetch headers, and app version string usually bypasses this at low request volumes.
- **Rate limits** — will appear; use exponential backoff with jitter.

---

## 3. Part 2 — QuickShelf mock: full decoded behaviour

Decoded from the `_BLOB` in `quickshelf_mock.py` (zlib + base64 → JSON). No need to re-decode; use this directly.

```json
{
  "seed": "qs-2026-v1",
  "alias": {"S07": "S03"},
  "slow": "S10",
  "bad_day": "2026-11-09",
  "bad_stores": ["S01","S02","S04","S05","S06"],
  "push_from": "2026-11-11",
  "push_city": "Bengaluru",
  "push_kws": ["protein bar","energy bar"],
  "push_brand": "Brawn",
  "hero_type": "protein bar",
  "hero_out": ["S04","S05"],
  "hero_from": "2026-11-11",
  "empty": [["matcha powder","Pune"]],
  "moved": null
}
```

**What this means for the build:**

| Config key | Business meaning | Build implication |
|---|---|---|
| `alias: S07→S03` | S07 (Indiranagar 100ft Rd) is the same dark store as S03 (Indiranagar) | Dedup S07 to S03 at ingest; never query S07 directly |
| `slow: S10` | Baner (Pune) stalls 30% of the time for 8 seconds | Per-request timeout ~10s; lower concurrency for S10 |
| `bad_day: 2026-11-09, bad_stores: [S01,S02,S04,S05,S06]` | Nov 9 outage: pages 2–3 return 502 for 5 Bengaluru stores | Mark affected triples as `partial`; keep page 1 results |
| `push_from: 2026-11-11, push_brand: Brawn` | Brawn takes sponsored slots 1 and 5 on protein bar + energy bar in Bengaluru from Nov 11 | Key business story: competitor ad push. Dashboard must surface this. |
| `hero_out: [S04,S05], hero_from: 2026-11-11` | Peakfuel protein bar OOS in Whitefield + Jayanagar from Nov 11 | Stockout alert. The combined effect with the Brawn push is the main narrative. |
| `empty: [["matcha powder","Pune"]]` | Matcha powder has no results in Pune (deterministic, seeded) | Genuine empty — distinguish from soft fail by re-query. Expect this to stay empty on all re-queries. |
| `moved: null` | No store redirect in this version | No special handling needed |

**Crawl space (computed):**
- 11 unique stores × 12 keywords × 14 days × 3 pages = **5,544 requests**
- At 12 req/s: **~7.7 minutes** minimum (without retries, soft-fail re-queries, or S10 stalls)
- Hard outage on Nov 9: **120 requests** will deterministically 502 (5 stores × 12 keywords × 2 pages)
- Expected soft fails: **~222** (4% of 5,544) — will trigger re-queries

---

## 4. Text-to-SQL vs RAG for the ask-box

**The requirement from the brief:** "Show us how you know its answers are right."

**Why Text-to-SQL wins:**

The key brand manager questions are aggregation queries:
- "How did we do on protein bar this week?" → `SELECT SUM(weighted_visibility) ... WHERE keyword='protein bar' AND day >= ...`
- "Where did we lose ground?" → `SELECT store, keyword, avg_rank ... GROUP BY store, keyword ORDER BY rank_change DESC`
- "Is anything out of stock?" → `SELECT product, store, day FROM stock_alerts WHERE brand='Peakfuel' AND in_stock=FALSE`

These queries require exact numbers, grouping, and trend computation. RAG over text chunks cannot reliably answer them — an LLM summarising raw text may hallucinate totals or miscount positions.

With Text-to-SQL:
- The LLM receives a question + a schema description + a small catalogue of pre-defined views
- It generates SQL (or picks from named views)
- The app runs the query and returns exact rows
- The LLM narrates the result, including the numbers
- The UI can show the SQL alongside the answer — auditable, reproducible

**Risk:** The LLM may generate invalid SQL. Mitigation: define 8–10 named aggregate views covering the common questions, and let the LLM select from those views with optional filters. Fallback to free-form SQL only when no named view fits.

---

## 5. The key business narrative the dashboard must tell

On Nov 11, Peakfuel's visibility on `protein bar` (the highest-volume keyword at 92,000 monthly searches) drops from two compounding causes:

1. **Brawn's ad push:** Takes sponsored positions 1 and 5 on `protein bar` and `energy bar` in all Bengaluru stores. This pushes Peakfuel's organic results down and displaces any Peakfuel ads.
2. **Peakfuel's own stockout:** Peakfuel protein bar goes OOS in S04 (Whitefield) and S05 (Jayanagar) from Nov 11. An OOS product still appears in search but can't convert.

A dashboard that shows only "visibility dropped on Nov 11" is insufficient. The correct dashboard separates:
- Visibility loss from competitor ad displacement (organic rank change, sponsored slot change)
- Visibility loss from own stock (OOS flag, store-level)
- The two are independent causes that happen to coincide

This is the signal the brief is testing for. `background.md:10` says explicitly: "When sales or visibility drop, check stock before blaming competition."
