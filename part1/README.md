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
| `data/runs/<date>/<locality>/<keyword>/page_NN.json` | Every search page as received, including the empty page that ended the search |
| `data/runs/<date>/outcomes.json`, `crawl.log` | Per-search status and the run log |
| `data/catalog/<variant>.json` | Product details (brand), shared across days |
| `output/zepto_search_results_<date>.csv` | The deliverable CSV |
| `output/coverage_<date>.json` | Status of all 30 searches, totals, and a Max Protein summary |
| `output/raw_samples/<date>/` | A few raw replies for review |

`data/` is git-ignored; `output/` is committed.

## CSV columns

The brief's columns come first: `locality, keyword, position, product, brand, sponsored, price, in_stock, units_available, store_id, crawled_at`. Then:

- `page`, `mrp`, `pack_size`, `product_variant_id`, `store_product_id`: trace each row back to its raw reply.
- `duplicate_of_position`: the earlier position of a product repeated in the same search. Both rows are kept.
- `is_target_brand`: `yes` for Max Protein rows.

Prices are rupees. `position` counts every returned row in order across pages. `store_id` is the primary store the location resolved to, re-checked before every keyword.

## Safety

- The client refuses every tool except `get_location_serviceability`, `search_products` and `get_product_details`. The server can also edit carts and place real orders.
- Login asks for read scopes only. Tokens are stored in `~/.zepto-crawl/`, outside the repo, and are never printed.
- Calls are at least 3 seconds apart, with backoff on failures and `Retry-After` honoured.
- The delivery location is held per Zepto account, not per connection. Don't use Zepto's MCP anywhere else (for example in a Claude chat) while a crawl runs: it can switch the crawler's store. The crawler re-sets and checks the store before every keyword, but cannot see a switch in the middle of one.

## Tests

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
```
