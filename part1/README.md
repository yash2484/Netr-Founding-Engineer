# Part 1: Zepto search crawl

Collects Zepto search results for 3 Bengaluru localities and 10 keywords, and exports the CSV the brief asks for.

**Data source:** Zepto's official MCP server (`https://mcp.zepto.co.in/mcp`), called from this Python code as an MCP client. It is not the endpoint Zepto's storefront itself calls; the writeup explains why.

## Run

Needs Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
cd part1
uv sync
uv run python -m zepto_crawl login    # opens the browser for phone number + OTP, once
uv run python -m zepto_crawl check    # confirms the three read-only tools and their parameters
uv run python -m zepto_crawl crawl    # all 30 searches; run it again to resume after a stop
uv run python -m zepto_crawl export   # CSV, coverage report and raw samples into part1/output/
```

- `crawl --date YYYY-MM-DD` resumes a given day. The default is today in India time.
- `--locality <slug>` and `--keyword "<keyword>"` (both repeatable) narrow a run.
- The first run takes about 75 minutes: roughly 270 search calls plus about 1,000 one-time product lookups for brand, 3 seconds apart. Later days reuse the brand cache.

## What it writes

| Path | Contents |
|---|---|
| `data/runs/<date>/<locality>/binding.json` | The store the location resolved to at the start of the run |
| `data/runs/<date>/<locality>/binding_checks/` | The re-check of that store made before each keyword |
| `data/runs/<date>/<locality>/store_checks/` | The product-details reply made after each search, showing the account was still on that store |
| `data/runs/<date>/<locality>/<keyword>/page_NN.json` | Every search page as received, including the empty page that ended the search |
| `data/runs/<date>/<locality>/<keyword>.discarded-N/` | Pages set aside because the store changed during the search; the search is fetched again |
| `data/runs/<date>/outcomes.json`, `crawl.log` | Per-search status and the run log |
| `data/catalog/<variant>.json` | Product details (brand), shared across days |
| `output/zepto_search_results_<date>.csv` | The deliverable CSV |
| `output/coverage_<date>.json` | Status of all 30 searches, totals, and a Max Protein summary |
| `output/raw_samples/<date>/` | A few raw replies for review |

`data/` is git-ignored; `output/` is committed.

## CSV columns

The brief's columns come first: `locality, keyword, position, product, brand, sponsored, price, in_stock, units_available, store_id, crawled_at`. Then:

- `search_status`: the search's coverage status (`complete`, `truncated`, `failed`, `incomplete`). Only `complete` rows come from a search read to its end.
- `page`, `mrp`, `pack_size`, `product_variant_id`, `store_product_id`: trace each row back to its raw reply.
- `duplicate_of_position`: the earlier position of a product repeated in the same search. Both rows are kept.
- `is_target_brand`: `yes` for Max Protein rows.

Prices are rupees. `position` counts every returned row in order across pages. `store_id` is the primary store the location resolved to, re-checked before every keyword.

A search ends at the first empty page, once the page after it is also empty: rows can drop out after paging, so one empty page can sit mid-list. The cap is 30 pages per search.

What the data cannot show (also listed under `caveats` in the coverage file):

- `sponsored` is Zepto's `isAd` flag as the MCP returns it. It was `no` on every row of the 2026-11-30 crawl. Whether the MCP marks sponsored slots at all is unverified until a storefront spot-check, so `no` is not proof of no ads.
- MCP search results appear to leave out out-of-stock products, so `in_stock` is almost always `yes`. Stock-outs are unmeasured here, not zero.

## Safety

- The client refuses every tool except `get_location_serviceability`, `search_products` and `get_product_details`. The server can also edit carts and place real orders.
- Login asks for read scopes only. Tokens are stored in `~/.zepto-crawl/`, outside the repo, and are never printed.
- Calls are at least 3 seconds apart, with backoff on failures and `Retry-After` honoured. The MCP SDK hides HTTP status from tool errors, so the client reads status and `Retry-After` through an HTTP response hook.
- After 5 calls in a row fail every retry, the crawl stops (exit code 3) instead of pressing on. Saved pages are kept; rerun later to resume.
- The delivery location is held per Zepto account, not per connection. Don't use Zepto's MCP anywhere else (for example in a Claude chat) while a crawl runs: it can switch the crawler's store. The crawler re-sets and checks the store before every keyword. After each search it asks for one product's details without re-binding: if the store-specific `storeProductId` no longer matches page 0, the search is marked failed and fetched again. A switch that is undone before that check goes unseen.

## Tests

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
```
