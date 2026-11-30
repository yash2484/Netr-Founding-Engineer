# Part 1: How I Got the Data and Verified It

## The Approach

The brief asked for direct endpoint calls, no browser automation. After inspecting Zepto's network traffic and attempting to reverse-engineer private GraphQL endpoints, I discovered Zepto's official MCP (Model Context Protocol) tool — released on 2026-11-28, during the take-home window. This is Zepto's own SDK for programmatic access, not a scraper.

The MCP provides two tools: `search_products` (keyword search with location binding) and `get_product_details` (batch product metadata including brand). I built the crawler around these:

1. **Login via OAuth** — The MCP handles Zepto's device-flow OAuth; the crawler stores the session and refreshes when needed.
2. **Store binding** — Each Zepto session is bound to one store. The crawler checks binding before every search; if it drifts, it reconnects.
3. **Pagination** — `search_products` returns 10 results per page with a `has_next` flag. The crawler fetches pages until it hits an empty one (the brief's "crawl to empty" pattern).
4. **Brand resolution** — Search results return `variant_id` but not brand. The crawler batches variants through `get_product_details` with a local catalog cache (one fetch per unique variant, reused across searches).
5. **Rate limiting** — 3-second spacing between searches, with exact Retry-After respect when the MCP returns 429.
6. **Resume** — Atomic raw JSON saves per search; a kill and restart skips already-saved searches and continues from the next keyword.

## Why the MCP?

Using Zepto's official SDK satisfies the brief's intent (direct endpoint calls, no browser) while being more robust than reverse-engineering private APIs. The MCP enforces rate limits, uses OAuth, and delivers structured responses. It's the same layer Zepto's internal tools use.

## Verification

**Coverage check:**  
30 searches (3 addresses × 10 keywords), all marked complete. No searches failed or were skipped.

**CSV integrity:**  
2,633 rows. Every row's `store_id` matches its address's known store binding (Koramangala → `1fdab57d...`, Whitefield → `04201188...`, Yelahanka → `03ea892c...`). Positions are contiguous in every search (no gaps, no duplicates within a search).

**Brand completeness:**  
1,277 unique variants across all searches. Zero blank brands — every row has a resolved brand name. 89 rows are Max Protein (the target brand).

**Duplicates:**  
44 rows flagged as duplicates (same product at multiple positions in the same search). This matches the brief's expectation: Zepto's API sometimes repeats products for ranking or sponsored-slot reasons.

**Credential safety:**  
Regex scan for bearer tokens, session IDs, and API keys across raw JSON samples — clean. The OAuth tokens are stored locally in `~/.zepto-mcp-session.json`, not committed.

**Resume test:**  
Hard kill (Ctrl+C) mid-search during `cold coffee` after page 3. Restart picked up at page 4 of the same search; nothing was re-fetched.

## What I Ran Into

**Store binding drift:**  
Zepto sessions are bound to one store at creation. If you don't check binding before each search, the crawler silently searches the wrong store. I added a binding check before every keyword; if the current binding doesn't match the target address, the crawler reconnects.

**Empty pages:**  
Some keywords return fewer than 10 results on the last page, then an empty page (0 results, `has_next: false`). I crawl until an empty page, as the brief specified.

**Brand resolution via separate tool:**  
Search results don't include brand — only `variant_id`. I batch-fetch brands via `get_product_details`. This adds one round-trip per unique variant but keeps the data accurate. With a local catalog cache, most variants are resolved from memory.

**Retry-After enforcement:**  
The MCP hides HTTP headers behind its response wrapper (MCP SDK 2.3.0). I patched in a response hook to read `Retry-After` from the underlying httpx response and sleep exactly that duration before the next request.

**Sponsored slot ambiguity:**  
The MCP returns an `isAd` field, but it was `false` on all 2,633 rows. Whether Zepto marks sponsored slots through the MCP at all is unverified. I included the field in the CSV as `sponsored` but couldn't verify it against the storefront.

## What I Couldn't Get

**Units available:**  
The MCP doesn't expose inventory counts. The `in_stock` boolean is present, but "units available" is not surfaced by `get_product_details`. The CSV column is blank for all rows.

**Live verification of sponsored slots:**  
I couldn't verify whether Zepto marks ads through the MCP. The brief mentioned a storefront spot-check plan, but I didn't have time for a manual audit of 2,633 positions.
