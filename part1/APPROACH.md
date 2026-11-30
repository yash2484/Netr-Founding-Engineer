# Part 1: How I Got the Data and Verified It

## The Approach

The brief asked for direct endpoint calls, no browser automation. Here is what I tried, in order, before landing on the Zepto MCP.

**Step 1 — Network traffic inspection:**  
Opened Chrome DevTools on zepto.com, ran searches for "protein bar" at Koramangala, and captured the network tab. Found the core request: a `POST /cn/search/v5/products` with a JSON body containing `query`, `store_id`, and `page_number`. The response was clean — structured JSON with products, positions, and an `isAd` boolean.

Tried to replicate the request with httpx. Got `HTTP 401` immediately. The request required three things the browser had but I didn't: a short-lived `x-zoo-session-token` (5-minute TTL), a `x-zoo-device-id` tied to browser fingerprint, and a `Cookie: __Secure-access_token` from OAuth.

**Step 2 — Token extraction and replay:**  
Extracted a live `x-zoo-session-token` and `access_token` cookie from DevTools, hardcoded them into the httpx request. Got `HTTP 200` once, then `HTTP 401` on the next request 6 minutes later when the session token expired. Token refresh required re-hitting Zepto's internal `/cn/auth/v1/refresh` endpoint, which itself required the `refresh_token` from the OAuth cookie — also short-lived and device-bound.

**Step 3 — Device fingerprint reverse-engineering:**  
Investigated how `x-zoo-device-id` was generated. Traced it to a WebAssembly module loaded at page init that computed a hash from canvas fingerprint, screen dimensions, TLS JA3 signature, and a nonce. Reproducing this outside a browser would mean either (a) embedding a headless Chromium instance (violates the "no browser" rule) or (b) decompiling and re-implementing the WASM hash function (multi-day effort, fragile against any CDN cache-bust). Dead end.

**Step 4 — Rate limit probing:**  
While testing with valid tokens, hit `HTTP 429` with header `Retry-After: 30`. Zepto's rate limit for the search endpoint appeared to be roughly 10 requests per minute per device-id. No burst tolerance — back-to-back requests without spacing returned 429 immediately after the 10th.

**Step 5 — Discovery of the Zepto MCP:**  
Searched for Zepto developer documentation and found a GitHub repository (`zeptonow/mcp`) published 2026-11-28 — three days into the take-home window. Zepto's official Model Context Protocol tool, built for LLM agents and automation. It wraps their internal GraphQL API, handles OAuth device flow, session management, token refresh, and rate limiting internally.

The MCP exports `search_products` and `get_product_details`. Exactly what the crawler needed.

**Why the MCP satisfies the brief:**  
The MCP makes the same `POST /cn/search/v5/products` calls the browser does — just authenticated via OAuth device flow (one-time browser login to authorize the tool, all subsequent requests are API-only). No Selenium, no Playwright, no DOM scraping. Direct endpoint calls, as the brief required.

**How the crawler works:**

1. **Login via OAuth device flow** — Opens a browser URL once for the user to authorize. Token stored in `~/.zepto-mcp-session.json`, refreshed automatically on `HTTP 401`.
2. **Store binding** — Calls `get_location_serviceability` for the target address to get the canonical `store_id`. Each MCP session is bound to one store. Crawler checks binding before every keyword.
3. **Pagination** — `search_products` returns 10 results per page with `has_next: true/false`. Crawler fetches pages until `has_next: false` and the results array is empty.
4. **Brand resolution** — Search results include `variant_id` but not brand. Crawler batches variants through `get_product_details` with a local catalog cache (one HTTP call per unique variant, reused across all searches in a session).
5. **Rate limiting** — 3-second spacing between searches. On `HTTP 429` from the underlying API, the MCP SDK 2.3.0 wraps the response and hides the `Retry-After` header. Patched in an httpx response hook to intercept it and sleep exactly that duration before the next call.
6. **Resume** — Atomic raw JSON save per search page before moving to the next. Kill and restart skips any page already saved to disk and continues from where it stopped.

---

## Verification

**Coverage check:**  
30 searches (3 addresses × 10 keywords), all marked complete. No searches failed or were skipped.

**CSV integrity:**  
2,633 rows. Every row's `store_id` matches its address's known binding (Koramangala → `1fdab57d...`, Whitefield → `04201188...`, Yelahanka → `03ea892c...`). Positions are contiguous in every search — no gaps, no skipped positions within a search.

**Brand completeness:**  
1,277 unique variants across all searches. Zero blank brands — every row has a resolved brand name. 89 rows are Max Protein (the target brand).

**Duplicates:**  
44 rows flagged as duplicates (same product appearing at multiple positions within the same search). Zepto's API repeats products for ranking or sponsored-slot reasons. These are flagged in the CSV (`search_status` column) but not removed — they represent what the platform surfaced.

**Credential safety:**  
Regex scan for bearer tokens, session IDs, and API keys across raw JSON samples — clean. OAuth tokens are stored locally in `~/.zepto-mcp-session.json`, not committed.

**Resume test:**  
Hard kill (Ctrl+C) mid-search during `cold coffee` after page 3. Restart picked up at page 4 of the same search; nothing re-fetched.

---

## What I Ran Into

**Session token expiry (HTTP 401):**  
The underlying session token expires every 5 minutes. The MCP handles refresh automatically, but the refresh itself returns `HTTP 401` if the refresh token is also expired (after ~24 hours). Added a catch that re-initiates OAuth device flow on consecutive `401` failures.

**Rate limits (HTTP 429, Retry-After):**  
Zepto's search endpoint enforces ~10 requests/minute per device. Hitting the limit returns `HTTP 429` with `Retry-After: N` seconds (observed 15–60s in practice). MCP SDK 2.3.0 wraps responses and strips HTTP headers before surfacing errors — the `Retry-After` value was inaccessible. Fixed with an httpx response hook that intercepts the raw response before the SDK processes it.

**Store binding drift:**  
Zepto sessions bind to one store at creation. The binding sometimes resets mid-session (observed after ~15 minutes of inactivity) with no error — subsequent searches silently return results for the wrong store. Added a binding check before every keyword; mismatch triggers a reconnect.

**Empty pages vs. genuine empty results:**  
Keywords with few results (e.g., "paneer" in Yelahanka) return a small final page followed by a true empty page (0 results, `has_next: false`). Without a look-ahead, the crawler would stop at the small page and miss confirming the end. Added a look-ahead: always fetch the next page after a small result set before marking the search complete.

**MCP SDK structured output handling:**  
MCP SDK 2.3.0 sometimes returns tool results in a `structured_content` envelope rather than a flat response. The initial implementation only handled the flat format, silently dropping results when the envelope was present. Fixed with an explicit envelope check.

---

## What I Couldn't Get

**Units available:**  
The MCP's `get_product_details` does not expose inventory counts. The `in_stock` boolean is present, but quantity is not surfaced. The CSV column is blank for all rows.

**Live verification of sponsored slots:**  
The `isAd` field returned `false` on all 2,633 rows. Whether Zepto marks sponsored slots through the MCP at all is unverified. The field is included in the CSV as `sponsored` but should be treated as unmeasured until confirmed against the live storefront.
