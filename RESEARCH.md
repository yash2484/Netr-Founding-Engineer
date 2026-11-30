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
| [zeptonow/mcp](https://github.com/zeptonow/mcp) | — | Zepto's official hosted MCP | **Used for Part 1** as a disclosed fallback (see DECISIONS D01) |

**Why all browser-automation MCPs are rejected for Part 1:**

The brief is explicit: "Don't just drive a real browser. Find the endpoints the platform itself calls, and call them directly." All three browser-automation tools violate this. `quick-commerce-mcp`'s README even states: "It does not call private app APIs." That is precisely what Part 1 requires.

Additionally, none of these tools support:
- Programmatic location-setting (they rely on interactive login + manual address selection)
- Looping 10 keywords × 3 addresses systematically
- Producing the required CSV columns

**The official Zepto MCP (`zeptonow/mcp`):**

Part 1's data source (decided 2026-11-28). It is Zepto's official agent API on a separate host, not the endpoint the storefront itself calls, so the Part 1 writeup must present it as a fallback after the direct-endpoint attempt in section 2.

README facts (read 2026-11-27):
- Remote HTTP server at `https://mcp.zepto.co.in/mcp`, not local stdio. Claude Code: `claude mcp add --transport http --scope user zepto https://mcp.zepto.co.in/mcp` (added at user scope 2026-11-27, status "Needs authentication").
- Auth is OAuth with an Indian mobile number + OTP in the browser.
- README documents four capability areas only: search, cart (add/update/remove), order placement, order history. No tool names, parameter schemas, result fields, pagination, or address-switching are documented. These have to be learned by connecting.
- Not a sandbox: orders placed through it are real orders. Never call cart or order tools during audits.

Live validation (2026-11-28, about 21:13-21:18 IST, authenticated, read-only tools only). Supersedes the 2026-11-27 audit notes. 14 calls, no errors, no 429. The 11-27 audit's raw responses (13 calls: Koramangala `protein bar` pages 0–8, page 0 at Whitefield and Yelahanka, Koramangala `peanut butter` page 0, one details call at Yelahanka) stay in `zepto-mcp-audit/` as the record of that run.

- **Tools.** Used: `get_location_serviceability(latitude, longitude)`, `search_products(query, pageNumber=0)`, `get_product_details(product_variant_id)`. Never call: `update_cart`, `add_saved_address`, `update_user_name`, `update_drop_zone`, any `create_*order`. `select_store` refers to a `list_all_stores` tool the server does not expose. Search tool descriptions tell agents to call `get_past_order_items` first; that is shopping-assistant guidance and a crawler ignores it.
- **Location.** Serviceability returns formatted text, not JSON: `Primary store ID: <uuid>`, `Secondary Store ID: <uuid>`, `Tertiary Store ID: <uuid>`, ETA, store type, and "This location has been linked to your current session for future requests." Pins (OSM Nominatim) and primary stores:
  - Koramangala 5th Block, 560095: (12.9348429, 77.6189768) -> `796c71f3-568e-4d6d-8767-87285ad4f23a`
  - Whitefield (ITPL Main Road), 560066: (12.9874754, 77.7360728) -> `1a2ba310-07de-4a70-946c-b54f2a487646`. OSM has no road named "ITPL Main Road"; the pin is the "ITPL" stop on Whitefield Road.
  - Yelahanka New Town, 560064: (13.0978039, 77.5811889) -> `99949ff5-2335-4704-bbdf-b8f86a90c811`
  - All nine primary/secondary/tertiary IDs are distinct. Re-binding Koramangala later returned the same three IDs.
- **Search.** Returns `{products[], query, totalCount}`. 10 rows per page, `pageNumber` starts at 0, `totalCount` is the row count of that page only. Pages 0 and 1 share no variants. Empty page: `{"products":[],"query":"protein bar","totalCount":0}`. Depth varies by day: Koramangala `protein bar` ended with 4 rows on page 8 (84 results) on 11-28, against 90 on 11-27. It varies far more by keyword: 30 (`paneer`) to 130 (`ice cream`) on the 11-30 full crawl.
- **Row keys (12).** `id`, `productVariantId`, `variantId`, `cartProductId` (all four identical), `storeProductId`, `name`, `price`, `mrp` (paise), `imageUrl`, `packSize`, `availableQuantity`, `isAd`. No brand, store ID, position or category.
- **Store binding evidence.** `protein bar` page 0 at Koramangala vs Whitefield: same 10 variants, positions 4 and 6 swapped, every `storeProductId` different, quantities different, prices equal. Repeating Koramangala `protein bar` page 0 about 4 minutes later gave a byte-identical response.
- **Sponsored.** `isAd` was false on all 64 rows observed. In-page duplicates: Koramangala `peanut butter` page 0 repeats `a2b3f4dd` at positions 6 and 10 (positions 4 and 10 on 11-27); Yelahanka `chips` page 0 repeats `cff91b9e` at positions 2 and 10; same `storeProductId` each time. Unverified hypothesis: position 10 is a sponsored placement served with the ad flag stripped. Needs a storefront spot-check.
- **Stock.** `availableQuantity` was at least 1 on every row (max 339), so out-of-stock items appear to be left out of search results.
- **Product details.** Adds `brand`, `brandId`, `category`, `subcategory`, `discountPercent`, `isInStock`, ratings, seller and manufacturer. It follows the bound store: for `1fdab57d`, `storeProductId`, `sellingPrice`, `mrp` and `availableQuantity` matched the search row at Koramangala (12) and at Whitefield (16). The 11-27 mismatch at Yelahanka did not reproduce. `brand` is "Max Protein" for "RiteBite Max Protein ..." products, so brand cannot be parsed from the name. `brandId` is identical across stores.
- **Auth.** `https://mcp.zepto.co.in/.well-known/oauth-protected-resource` names auth server `https://auth.zepto.co.in` and scopes `tools:read`, `tools:write`, `dev.ucp.shopping.catalog.search:read`, `dev.ucp.shopping.catalog.lookup:read`, `dev.ucp.common.location.search:read`, `dev.ucp.common.location.lookup:read`, plus cart, order and checkout manage scopes. An unauthenticated POST to `/mcp` returns 401 with `WWW-Authenticate: Bearer resource_metadata=..., scope="tools:read"`. Auth server metadata: dynamic registration at `/register`, PKCE `S256`, token endpoint auth `none` allowed, grants `authorization_code` and `refresh_token`.
- **Rate limits.** None documented, none hit.
- **Python SDK.** `mcp` 2.3.0 (on `httpx2`). `mcp.Client` layers a response cache, so the crawler uses `ClientSession` with `streamable_http_client` and `OAuthClientProvider` directly.

Live findings from the standalone Python client (2026-11-29):

- **Login.** Dynamic registration succeeded and issued a client ID. The SDK requested `scope=tools:read` (the scope named in the server's 401), narrower than the five read scopes in the client metadata. With that token, `list_tools` still returns all 23 tools, so the scope does not hide write tools; the crawler's allowlist is what keeps them out of reach.
- **Reply shapes.** `search_products` and `get_product_details` return a readable summary as the text block (for example `Found 10 products for "protein bar": 1. RiteBite ... - ₹78 (1 pc (50 g))`) and the JSON as `structured_content`. Claude Code had been displaying the structured part, which is why the validation above saw JSON. `get_location_serviceability` is text only (`structured_content` is null). The crawler parses `structured_content` first and saves both.
- **Binding scope.** A brand-new MCP session returned search results before any location call, so the store binding is held per account (or per OAuth client), not per session. Another Zepto MCP session on the same account (for example Claude Code) can change the crawler's store mid-run. The crawler re-binds and checks the store before every keyword; no other Zepto session should run during a crawl.

---

## 2. Part 1 — Zepto API: discovered architecture (REA session, 2026-11-27)

> Historical record of the direct-endpoint attempt, kept for the writeup. Not conclusive: the `_rsc` value used was a placeholder, and the GraphQL operation names were guessed, not captured from Zepto's client. Part 1 now uses the MCP (section 1).

### Architecture summary

Zepto's web app (`zepto.com`) is a Next.js 15 app with Partytown service worker integration. All XHRs from the app are routed through the Partytown service worker, which runs in a separate browser context. This means:
- CDP Network domain on the main page does not see any bff-gateway calls
- Standard XHR/fetch intercept in the main window context doesn't work
- REA's passive `inspect_web_page` / `observe_web_session` captures navigation metadata only, not XHR payloads
- AWS WAF blocks all direct programmatic HTTP requests (returns a JS challenge page)

### Confirmed API facts

**Base domain:** `https://bff-gateway.zepto.com`

**Location mechanism (confirmed):** Location is set via cookies AND query params simultaneously:
- Cookie `latitude=12.9253103`
- Cookie `longitude=77.6367039`  
- Cookie `serviceability` — URL-encoded JSON containing `primaryStore.storeId`
- Cookie `user_position` — URL-encoded JSON with full location object

**Store resolution:** `GET https://bff-gateway.zepto.com/lms/api/v2/get_page?latitude=X&longitude=Y&page_type=HOME&version=v2&page_size=3&enforce_platform_type=DESKTOP`
- Returns store data including `storeId` for the given lat/lng
- This is the pre-call needed to resolve a pincode/coordinates to a `storeId`

**Auth cookies required:**
- `aws-waf-token` — AWS WAF bypass token (browser-generated, session-bound)
- `isAuth=true`
- `user_id` — UUID
- `session_id` — UUID  
- `csrfSecret` — short random string
- `XSRF-TOKEN` — encoded token
- `device_id` — UUID
- `unique_browser_id` — numeric

**App version header:** `appversion: 18.2.11`

**GraphQL endpoint:** `POST https://bff-gateway.zepto.com/api/v1/gateway/graphql/`
- Wraps responses in `{"data": {"app": ..., "user": ...}}`
- Introspection disabled; exact operation names not yet recovered

### Key discovery: Next.js RSC search endpoint

Zepto's search results are **server-rendered via React Server Components**. The browser fetches:

```
GET https://www.zepto.com/search?query=KEYWORD&_rsc=TOKEN
Headers:
  accept: text/x-component
  rsc: 1
  Cookie: [full auth cookie string including lat/lng/serviceability]
```

This returns a 200KB+ RSC payload containing the full product listing. Product data confirmed present in the response (`"brand"`, `"price"`, `"mrp"` fields). This is the most accessible data endpoint — it doesn't require knowing the internal bff-gateway search path.

**Store resolution for different addresses:** The `serviceability` cookie must match the lat/lng. For each of the 3 Bengaluru addresses, the flow is:
1. Set `latitude`, `longitude`, `user_position` cookies to the address coords
2. Call `/lms/api/v2/get_page?latitude=X&longitude=Y...` to get the `storeId`
3. Set `serviceability` cookie with the new `storeId`
4. Call `/search?query=KEYWORD&_rsc=TOKEN` with updated cookies

### Auth strategy for the crawler

The `aws-waf-token` is browser-generated and session-bound. Options:
- **Recommended:** Use `browser_cookie_export` — export the session cookies from the CDP Chrome session and use them directly in `httpx` requests. The WAF token is valid for the session duration.
- The auth session from the REA CDP browser can be reused by extracting cookies via CDP `Network.getAllCookies` and passing them to Python `httpx`.

### Confirmed cookies (from live authenticated session, 2026-11-27)

```
device_id=<redacted>
aws-waf-token=<redacted>
isAuth=true
user_id=<redacted>
session_id=<redacted>
csrfSecret=<redacted>
XSRF-TOKEN=<redacted>
```

### Known challenges (confirmed, in order of difficulty)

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
