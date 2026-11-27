# Yash Init — Netr Founding Engineer Take-home

## Status: Planning complete. Ready for implementation.

---

## Original braindump

1. Read manually and braindumping whatever
2. I have explained the entire pipeline of what we're asked to do at the end of this document
3. I further want to go through the documentation provided — which will be treated as source of truth as it was provided by the founder. I will be running REA on the Zepto site so we're able to see where we can hit the API directly. When I myself was going through it, it had a lot of it proxied — when I logged in I found the endpoint with the cookie details which can be used to find further.
4. Separately I found existing MCPs for Zepto and Blinkit — we looked into them and evaluated them (see RESEARCH.md).

Files to maintain:
- `DECISIONS.md` — One entry per decision: choice, alternatives, why, date
- `PROGRESS.md` — Current phase, done, next
- `CLAUDE.md` — Project conventions
- `RESEARCH.md` — What we found (MCPs, endpoint discovery, mock analysis)
- `SPEC.md` — Will be created right before actual implementation

---

## Questions resolved with Jai

**Q1: CSV page depth for Part 1?**
Cover all pages up to 3 (up to 24 results). After ~24 positions the placement significance drops. This matches the API max (3 pages × 8 = 24). Go to page 4 if the platform serves it, but 24 is the practical ceiling.

**Q2: Frontend stack for Part 2?**
React + FastAPI. Minimal HTML if needed for quick pieces. Can reference Mobbin / 21st.dev for UI polish after core is done. Any stack is explicitly allowed.

**Q3: Text-to-SQL vs RAG for the ask-box?**
Text-to-SQL with a pre-built query library. Full deliberation in DECISIONS.md. Short version: the brief says "show us how you know its answers are right" — Text-to-SQL lets us show the SQL behind every answer. RAG can't do that for numerical queries. LLM-generated SQL risk is mitigated by routing most common questions through pre-defined aggregates.

**Q4: Default LLM for ask-box?**
No default. Works for both `OPENAI_API_KEY` and `ANTHROPIC_API_KEY`. User/founder brings their own key. README will show both.

**On the Zepto official MCP (zeptonow/mcp):**
Zepto released an official OAuth MCP at `https://mcp.zepto.co.in/mcp`. It is a consumer-facing integration for ordering, cart management, and order history — not for brand analytics or search position scraping. It uses OAuth and a real Zepto account. It is not suitable for Part 1 (which requires calling the raw search endpoints and setting delivery location programmatically). Noted as a supplementary research item in RESEARCH.md.

---

## Understanding of the problem

### Part 1 — Zepto (real platform)

Reverse-engineer Zepto's private search API. Call it directly (not via browser automation). Set delivery location for 3 Bengaluru addresses programmatically. Loop 10 keywords, paginate to ~3 pages, produce CSV.

The hard problems:
- Location setting: Zepto likely resolves a pincode/lat-lng to an internal `store_id` or `serviceability_id` via a pre-call. This needs to be captured from DevTools and replicated in code.
- Session/cookies: standard API key or bearer token approach, possibly tied to login.
- Rate limits and bot checks: document what hit us and how we handled it.

Output: CSV + raw JSON samples + half-page writeup.

### Part 2 — QuickShelf mock (end-to-end pipeline)

Build a production-grade data pipeline on a deliberately misbehaving local mock:

1. **Crawler** — resumable, respects rate limits, handles all failure modes
2. **Storage** — SQLite, raw table + derived views
3. **Checks** — coverage report per (store × keyword × day), soft-fail disambiguation, dedup S07
4. **Dashboard** — React frontend, FastAPI backend, single morning-view page for Peakfuel's brand manager
5. **Ask-box** — Text-to-SQL, shows evidence behind every answer, works with OPENAI or ANTHROPIC key

The headline business story the system must surface: on Nov 11, Peakfuel's visibility on `protein bar` drops due to two simultaneous causes — Brawn's ad push (takes sponsored slots 1 and 5 in Bengaluru) AND Peakfuel's own stockout in S04 and S05. A system that just says "visibility dropped" fails. One that separates competitor-driven loss from stock-driven loss, weighted by search volume, is what they want.
