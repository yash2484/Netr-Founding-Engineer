# Part 1 Zepto MCP Crawler Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A resumable Python crawler that pulls Zepto search results for 3 Bengaluru localities × 10 keywords through Zepto's official MCP and exports the brief's CSV, a coverage report and raw response samples.

**Architecture:** Pure modules (parsing, row building, storage) sit under a thin async layer: a throttled, allowlisted tool client wrapping an MCP `ClientSession`, and a crawler that binds one locality at a time, pages each keyword until an empty page, and resolves brands per unique variant. Raw tool responses are the source of truth on disk; resume reads them back; export rebuilds the CSV from them.

**Tech Stack:** Python 3.11, `mcp==2.3.0` (on `httpx2`, `pydantic` v2), pytest, ruff, uv.

**Spec:** `relevant-docs/founding-brief.md` (Part 1), `RESEARCH.md` section 1 (live validation 2026-11-28), `DECISIONS.md` D09–D12.

## Global Constraints

- Python `>=3.11`. Runtime dependency: `mcp==2.3.0` only. Dev: `pytest`, `ruff`. Deps live in `part1/pyproject.toml` (no `requirements.txt`).
- MCP endpoint `https://mcp.zepto.co.in/mcp`. Only these tools may ever be called: `get_location_serviceability`, `search_products`, `get_product_details`.
- At least 3.0 s between the end of one tool call and the start of the next. Honour `Retry-After` when present.
- OAuth scopes requested: `tools:read dev.ucp.shopping.catalog.search:read dev.ucp.shopping.catalog.lookup:read dev.ucp.common.location.search:read dev.ucp.common.location.lookup:read`.
- Tokens live in `Path.home() / ".zepto-crawl"`, never in the repo, never printed or logged.
- Localities, exact strings and pins:
  - `"Koramangala 5th Block, 560095"`, slug `koramangala-5th-block`, `12.9348429, 77.6189768`
  - `"Whitefield (ITPL Main Road), 560066"`, slug `whitefield-itpl-main-road`, `12.9874754, 77.7360728`
  - `"Yelahanka New Town, 560064"`, slug `yelahanka-new-town`, `13.0978039, 77.5811889`
- Keywords, in order: `protein bar, peanut butter, greek yogurt, cold coffee, energy drink, dark chocolate, muesli, ice cream, chips, paneer`.
- `PAGE_SIZE = 10`, `MAX_PAGES = 15`, `TARGET_BRAND = "Max Protein"`.
- CSV columns, in order: `locality, keyword, position, product, brand, sponsored, price, in_stock, units_available, store_id, crawled_at, page, mrp, pack_size, product_variant_id, store_product_id, duplicate_of_position, is_target_brand`.
- Every public function typed; `ruff check` and `ruff format --check` clean. Part 1 never imports or writes Part 2 code or data.
- All commands run from `part1/` with `uv run`.

## Review Focus

1. **Kill mid-write.** A crawl killed while saving leaves a truncated JSON; resume must treat it as missing and refetch, never crash or skip. Pinned in Task 3 (`test_truncated_file_reads_as_none`).
2. **Store silently changes.** Zepto (or another session on the same account) rebinds the store mid-run; the crawler must stop that locality and never mix two stores in one search. Pinned in Task 5 (`test_store_change_aborts_locality`).
3. **Transient empty page.** An empty page right after a full page of 10 can be a hiccup; it must be re-queried once before the search is called complete. Pinned in Task 5 (`test_empty_after_full_page_is_requeried`).
4. **Expired login mid-crawl.** An OAuth failure must stop the crawl with saved pages intact and a clear "run login" message, not retry forever. Pinned in Task 4 (`test_auth_error_not_retried`) and Task 5 (`test_auth_error_stops_crawl`).
5. **Serviceability text changes or location unserviceable.** No primary store ID must be a hard error with the raw text saved, never a blank `store_id`. Pinned in Task 1 (`test_parse_serviceability_rejects_text_without_primary`).

---

### Task 1: Project scaffold, config and response parsing

**Files:**
- Create: `part1/pyproject.toml`, `part1/src/zepto_crawl/__init__.py`, `part1/src/zepto_crawl/config.py`, `part1/src/zepto_crawl/parse.py`
- Create fixtures (from the 2026-11-28 validation captures, newline artifacts stripped): `part1/tests/fixtures/serviceability_koramangala.txt`, `search_kor_protein-bar_p0.json`, `search_kor_peanut-butter_p0.json`, `search_empty.json`, `details_1fdab57d_kor.json`
- Test: `part1/tests/test_parse.py`

**Interfaces:**
- Produces (`config.py`): `Locality(name: str, slug: str, latitude: float, longitude: float)` frozen dataclass; `LOCALITIES: tuple[Locality, ...]`; `KEYWORDS: tuple[str, ...]`; `MCP_URL`, `ALLOWED_TOOLS: frozenset[str]`, `READ_SCOPES: str`, `PAGE_SIZE`, `MAX_PAGES`, `MIN_INTERVAL_S = 3.0`, `TARGET_BRAND`, `TOKEN_DIR: Path`, `DATA_DIR: Path` (`part1/data`), `OUTPUT_DIR: Path` (`part1/output`).
- Produces (`parse.py`): `ParseError(ValueError)`; pydantic models `StoreBinding(primary: str, secondary: str | None, tertiary: str | None)`, `SearchRow(product_variant_id, store_product_id, name, price: int, mrp: int, pack_size: str | None, available_quantity: int, is_ad: bool)` (camelCase aliases, populate by alias), `SearchPage(query: str, total_count: int, products: list[SearchRow])`, `ProductInfo(product_variant_id: str, brand: str | None, brand_id: str | None, category: str | None, subcategory: str | None)`; functions `parse_serviceability(text: str) -> StoreBinding`, `parse_search_page(text: str) -> SearchPage`, `parse_product_details(text: str) -> ProductInfo`.

- [ ] **Step 1: Write `pyproject.toml`** (src layout, `[project] dependencies = ["mcp==2.3.0"]`, `[dependency-groups] dev = ["pytest", "ruff"]`, `[tool.pytest.ini_options] testpaths = ["tests"]`, ruff `line-length = 110`, target `py311`), then `uv sync`.
- [ ] **Step 2: Write the failing tests**

```python
def test_parse_serviceability_koramangala():
    b = parse_serviceability(fixture("serviceability_koramangala.txt"))
    assert b.primary == "796c71f3-568e-4d6d-8767-87285ad4f23a"
    assert b.secondary == "843e630a-7896-462d-b7cf-712140483ed3"
    assert b.tertiary == "83aac9aa-1afa-4758-a0a4-948e3720d4fc"

def test_parse_serviceability_rejects_text_without_primary():
    with pytest.raises(ParseError):
        parse_serviceability("Sorry, Zepto does not deliver to this location yet.")

def test_parse_search_page_fixture():
    p = parse_search_page(fixture("search_kor_protein-bar_p0.json"))
    assert (p.query, p.total_count, len(p.products)) == ("protein bar", 10, 10)
    first = p.products[0]
    assert first.product_variant_id.startswith("1fdab57d")
    assert (first.price, first.mrp, first.available_quantity, first.is_ad) == (7800, 8000, 12, False)

def test_parse_search_page_empty():
    assert parse_search_page(fixture("search_empty.json")).products == []

def test_parse_search_page_missing_field_raises():
    data = json.loads(fixture("search_kor_protein-bar_p0.json")); del data["products"][0]["availableQuantity"]
    with pytest.raises(ParseError):
        parse_search_page(json.dumps(data))

def test_parse_search_page_non_json_raises():
    with pytest.raises(ParseError):
        parse_search_page("Store not selected. Please call get_location_serviceability first.")

def test_parse_product_details():
    info = parse_product_details(fixture("details_1fdab57d_kor.json"))
    assert (info.brand, info.brand_id) == ("Max Protein", "54c402c6-ab56-4557-8dcf-c806afbf6d6c")
```

- [ ] **Step 3: Run** `uv run pytest tests/test_parse.py -v`. Expected: FAIL (import error).
- [ ] **Step 4: Implement `config.py` and `parse.py`.** Serviceability: regexes `Primary store ID:\s*([0-9a-f-]{36})`, `Secondary Store ID:`, `Tertiary Store ID:` (case-insensitive); no primary raises `ParseError` carrying the first 200 chars of text. JSON parsers wrap `json.JSONDecodeError` and `pydantic.ValidationError` into `ParseError`.
- [ ] **Step 5: Run** `uv run pytest tests/test_parse.py -v` and `uv run ruff check . && uv run ruff format --check .`. Expected: all pass.
- [ ] **Step 6: Commit** `feat(part1): scaffold package, config and MCP response parsers`.

### Task 2: CSV row builder

**Files:**
- Create: `part1/src/zepto_crawl/rows.py`
- Test: `part1/tests/test_rows.py`

**Interfaces:**
- Consumes: `SearchPage`, `SearchRow` (Task 1).
- Produces: `CSV_COLUMNS: tuple[str, ...]` (Global Constraints order); `FetchedPage(page: int, fetched_at: str, data: SearchPage)` frozen dataclass; `build_rows(locality: str, keyword: str, store_id: str, pages: Sequence[FetchedPage], brands: Mapping[str, str | None], target_brand: str) -> list[dict[str, str]]`.

- [ ] **Step 1: Write the failing tests**

```python
def test_positions_are_cumulative_across_pages():      # page 0: 10 rows, page 1: 4 rows -> positions 1..14
def test_short_middle_page_does_not_skip_positions():  # page 0: 9 rows, page 1: 10 rows -> positions 1..19, no gap
def test_duplicate_kept_and_flagged():                 # kor peanut butter p0: 10 rows; row 10 duplicate_of_position == "6", row 6 == ""
def test_price_and_mrp_in_rupees():                    # 7800 -> "78.00", 8000 -> "80.00"
def test_sponsored_and_stock_flags():                  # is_ad False -> "no"; qty 12 -> in_stock "yes", units "12"; qty 0 -> "no", "0"
def test_missing_brand_is_blank():                     # brands {} -> brand "", is_target_brand "no"
def test_target_brand_match_is_case_insensitive():     # brand "max protein" with target "Max Protein" -> "yes"
def test_row_keys_follow_csv_columns():                # list(row) == list(CSV_COLUMNS)
```

- [ ] **Step 2: Run** `uv run pytest tests/test_rows.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement `build_rows`.** Sort pages by `page`; position counts rows across pages from 1; `duplicate_of_position` is the first position of the same `product_variant_id` within this search; `crawled_at` is the page's `fetched_at`.
- [ ] **Step 4: Run** tests and ruff. Expected: pass.
- [ ] **Step 5: Commit** `feat(part1): build CSV rows with cumulative positions and duplicate flags`.

### Task 3: Raw response storage

**Files:**
- Create: `part1/src/zepto_crawl/storage.py`
- Test: `part1/tests/test_storage.py`

**Interfaces:**
- Produces: `Envelope` pydantic model (`tool: str, arguments: dict[str, Any], fetched_at: str, is_error: bool, text: str, structured_content: Any = None, context: dict[str, Any] = {}`); `slugify(text: str) -> str`; `RawStore(root: Path)` with `page_path(run_date, locality_slug, keyword, page) -> Path` (`runs/<date>/<loc>/<kw-slug>/page_00.json`), `failed_path(...)` (`page_00.failed.json`), `binding_path(run_date, locality_slug) -> Path` (`runs/<date>/<loc>/binding.json`), `binding_check_path(run_date, locality_slug, n: int) -> Path`, `catalog_path(variant_id) -> Path` (`catalog/<id>.json`, shared across days), `outcomes_path(run_date) -> Path`, `write(path, env) -> None`, `read(path) -> Envelope | None`, `saved_pages(run_date, locality_slug, keyword) -> list[tuple[int, Envelope]]`.

- [ ] **Step 1: Write the failing tests**

```python
def test_write_then_read_roundtrip(tmp_path):
def test_truncated_file_reads_as_none(tmp_path):        # write, then overwrite file with its first 40 bytes -> read() is None
def test_write_is_atomic(tmp_path, monkeypatch):       # os.replace raising mid-write leaves the previous file intact
def test_saved_pages_stop_at_first_gap(tmp_path):      # page_00, page_01, page_03 -> [0, 1]
def test_saved_pages_ignore_failed_files(tmp_path):    # page_00.json + page_01.failed.json -> [0]
def test_slugify():                                    # "protein bar" -> "protein-bar"; "Whitefield (ITPL Main Road)" -> "whitefield-itpl-main-road"
```

- [ ] **Step 2: Run** and expect FAIL.
- [ ] **Step 3: Implement.** Atomic write: temp file in the same directory, `flush` + `os.fsync`, then `os.replace`. `read` returns `None` on missing file, JSON error or validation error.
- [ ] **Step 4: Run** tests and ruff. Expected: pass.
- [ ] **Step 5: Commit** `feat(part1): atomic raw-response store with resume lookups`.

### Task 4: Throttled, allowlisted tool client

**Files:**
- Create: `part1/src/zepto_crawl/client.py`
- Test: `part1/tests/test_client.py`

**Interfaces:**
- Consumes: `ALLOWED_TOOLS`, `MIN_INTERVAL_S` (Task 1).
- Produces: `ToolResponse(text: str, is_error: bool, structured_content: Any, fetched_at: str)` frozen dataclass; `Tools` Protocol with `async def call(self, tool: str, arguments: dict[str, Any]) -> ToolResponse`; errors `ToolNotAllowedError`, `ToolCallFailed`, `AuthError`; `ZeptoTools(session, *, min_interval_s=3.0, max_attempts=4, backoff_base_s=5.0, read_timeout_s=60.0, clock=time.monotonic, sleep=asyncio.sleep, now=<UTC now>, jitter=random.random)` implementing `Tools`. `session` is anything with `async call_tool(name, arguments, read_timeout_seconds) -> CallToolResult`.

- [ ] **Step 1: Write the failing tests** (fake session, fake clock and sleep that record calls)

```python
async def test_refuses_non_allowlisted_tool():          # call("update_cart", {}) raises ToolNotAllowedError; session saw 0 calls
async def test_spacing_enforced():                     # 2nd call 0.5 s after 1st ends -> sleep(2.5) before it
async def test_retries_is_error_then_succeeds():       # is_error, then ok; jitter=0 -> sleep(5.0); 2 session calls; text of 2nd returned
async def test_honors_retry_after():                   # exception whose .response.headers["Retry-After"] == "12" (nested in an ExceptionGroup) -> sleep(12.0)
async def test_gives_up_after_max_attempts():          # 4 failures -> ToolCallFailed
async def test_auth_error_not_retried():               # mcp.client.auth.OAuthTokenError -> AuthError after 1 session call
async def test_joins_text_content():                   # two TextContent blocks -> joined with "\n"
```

- [ ] **Step 2: Run** and expect FAIL.
- [ ] **Step 3: Implement `ZeptoTools.call`.** Allowlist check before any I/O. Backoff `backoff_base_s * 2**(attempt-1) * (1 + 0.25 * jitter())` unless a `Retry-After` is found by walking `__cause__`, `__context__` and `ExceptionGroup.exceptions` for an object with `.response.headers`. `OAuthFlowError`, `OAuthTokenError`, `OAuthRegistrationError` and HTTP 401 become `AuthError` with no retry. Log tool name, arguments, attempt and elapsed time only.
- [ ] **Step 4: Run** tests and ruff. Expected: pass.
- [ ] **Step 5: Commit** `feat(part1): throttled MCP tool client with allowlist and backoff`.

### Task 5: Crawler orchestration

**Files:**
- Create: `part1/src/zepto_crawl/crawler.py`
- Test: `part1/tests/test_crawler.py` (with `FakeZepto` in `part1/tests/fakes.py`: scripted serviceability text per (lat, lng), page texts per (store, keyword), details per variant, optional one-shot overrides)

**Interfaces:**
- Consumes: `Tools`, `ToolResponse`, `AuthError`, `ToolCallFailed` (Task 4); `RawStore`, `Envelope` (Task 3); parsers (Task 1); config.
- Produces: `StoreChangedError(RuntimeError)`; `SearchOutcome(locality_slug: str, keyword: str, status: Literal["complete", "truncated", "failed"], pages: int, rows: int, note: str = "")`; `async bind_store(tools, store, run_date, loc) -> StoreBinding`; `async crawl_keyword(tools, store, run_date, loc, keyword, expected_primary) -> SearchOutcome`; `async resolve_brands(tools, store, variant_ids: Iterable[str]) -> dict[str, str | None]`; `async crawl(tools, store, run_date, localities=LOCALITIES, keywords=KEYWORDS) -> list[SearchOutcome]` (also writes `outcomes.json`).

Paging algorithm (the part the tests alone do not dictate):

```
saved = store.saved_pages(...)
if saved and saved[-1] is empty and its context["terminal"] is True: return complete (no tool calls)
bind_store(...) and assert primary == expected_primary   # before every keyword
page, prev_count = len(saved), rows on saved[-1] (None if none)
while page < MAX_PAGES:
    resp = search_products(query=keyword, pageNumber=page)
    on ParseError: bind_store again, retry once; second failure -> write failed_path, return failed
    if empty and (page == 0 or prev_count == PAGE_SIZE):
        re-query once; if the re-query has rows, treat it as this page and continue
    if empty: write page with context terminal=True; return complete
    write page; prev_count = rows; page += 1
return truncated
```

`bind_store`: calls serviceability, writes a binding-check envelope, writes `binding.json` on the first bind of the run, and raises `StoreChangedError` if a later primary differs. `crawl` processes localities in order; `StoreChangedError` marks that locality's remaining keywords `failed` with note `store changed: <old> -> <new>` and moves on; `AuthError` propagates. After a locality's keywords, it resolves brands for that locality's variants while the store is still bound. `resolve_brands` reads `catalog/<id>.json` first and only calls `get_product_details` for missing or unparseable entries; failures map to `None`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_crawls_until_empty_and_saves_terminal_page():  # 10,10,4,0 -> page_00..page_03 saved, complete, rows 24, 4 search calls
async def test_empty_after_full_page_is_requeried():          # 10, then empty once, then 10 on re-query, then 3, then 0 -> rows 23, complete
async def test_resume_skips_saved_pages():                   # page_00, page_01 pre-saved -> first search call has pageNumber 2
async def test_complete_search_makes_no_calls_on_resume():   # terminal page saved -> zero tool calls for that keyword
async def test_rebinds_before_every_keyword():               # 2 keywords -> serviceability called 3 times (initial + 2)
async def test_store_change_aborts_locality():               # binding.json says A, fake now says B -> locality outcomes failed, 0 search calls there
async def test_truncates_at_max_pages():                     # always 10 rows -> 15 search calls, status truncated
async def test_parse_error_rebinds_and_retries_once():       # first search text "Store not selected" -> extra bind, then success
async def test_brand_resolution_uses_cache():                # catalog file pre-saved for 1 of 3 variants -> 2 details calls
async def test_auth_error_stops_crawl():                     # AuthError on keyword 2 -> propagates; keyword 1 pages remain on disk
```

- [ ] **Step 2: Run** and expect FAIL.
- [ ] **Step 3: Implement `crawler.py`.**
- [ ] **Step 4: Run** the full suite and ruff. Expected: pass.
- [ ] **Step 5: Commit** `feat(part1): resumable crawl loop with store checks and brand resolution`.

### Task 6: Export (CSV, coverage report, raw samples)

**Files:**
- Create: `part1/src/zepto_crawl/export.py`
- Test: `part1/tests/test_export.py`

**Interfaces:**
- Consumes: `RawStore` (Task 3), `build_rows`, `FetchedPage`, `CSV_COLUMNS` (Task 2), parsers (Task 1).
- Produces: `ExportSummary(csv_path: Path, coverage_path: Path, rows: int, searches_complete: int, searches_total: int)`; `export_run(store: RawStore, run_date: str, out_dir: Path, localities=LOCALITIES, keywords=KEYWORDS, target_brand=TARGET_BRAND) -> ExportSummary`.

Outputs: `out_dir/zepto_search_results_<date>.csv`; `out_dir/coverage_<date>.json` with one entry per (locality, keyword): `status` (`complete` | `truncated` | `failed` | `missing`), `pages`, `rows`, `store_id`, `binding_checks_ok`, `first_crawled_at`, `last_crawled_at`, `note`; totals; and a target-brand block (rows, best position per search, count in positions 1–8 and 1–20). `out_dir/raw_samples/<date>/` gets each locality's `binding.json`, its `protein bar` `page_00.json` and terminal page, and one target-brand details envelope.

- [ ] **Step 1: Write the failing tests**

```python
def test_csv_header_is_csv_columns(tmp_path):          # header == list(CSV_COLUMNS)
def test_store_id_comes_from_binding(tmp_path):        # every row's store_id == binding primary
def test_missing_search_reported_not_zero(tmp_path):   # keyword with no pages -> coverage status "missing", no rows emitted
def test_coverage_rows_match_csv(tmp_path):            # sum of coverage rows == CSV data rows
def test_raw_samples_copied(tmp_path):                 # raw_samples/<date>/ contains binding + protein bar page_00 per locality
```

- [ ] **Step 2: Run** and expect FAIL.
- [ ] **Step 3: Implement `export_run`.** Brand comes from the catalog cache; status comes from `outcomes.json` when present, otherwise from the files on disk.
- [ ] **Step 4: Run** tests and ruff. Expected: pass.
- [ ] **Step 5: Commit** `feat(part1): export CSV, coverage report and raw samples`.

### Task 7: OAuth session and CLI

**Files:**
- Create: `part1/src/zepto_crawl/auth.py`, `part1/src/zepto_crawl/cli.py`, `part1/src/zepto_crawl/__main__.py`, `part1/README.md` (how to run only; the writeup is authored separately)
- Test: `part1/tests/test_auth.py`

**Interfaces:**
- Consumes: `ZeptoTools` (Task 4), `crawl` (Task 5), `export_run` (Task 6), config.
- Produces: `FileTokenStorage(directory: Path)` implementing `mcp.client.auth.TokenStorage` (`tokens.json`, `client.json`); `async wait_for_callback(port: int, timeout_s: float = 300.0) -> AuthorizationCodeResult`; `open_session(token_dir: Path = TOKEN_DIR, port: int = 33418) -> AsyncContextManager[ClientSession]` built from `OAuthClientProvider(server_url=MCP_URL, client_metadata=OAuthClientMetadata(client_name="zepto-crawl", redirect_uris=["http://localhost:33418/callback"], grant_types=["authorization_code", "refresh_token"], response_types=["code"], scope=READ_SCOPES, token_endpoint_auth_method="none"), storage=FileTokenStorage(...), redirect_handler=<print + webbrowser.open>, callback_handler=<wait_for_callback>)`, `httpx2.AsyncClient(auth=provider, timeout=httpx2.Timeout(30.0, read=300.0))`, `streamable_http_client(MCP_URL, http_client=...)` and `ClientSession`. CLI: `python -m zepto_crawl login | check | crawl [--date YYYY-MM-DD] [--locality SLUG] [--keyword KW] | export [--date YYYY-MM-DD]`; default date is today in Asia/Kolkata.

`check` prints the server's tool list, confirms the three allowlisted tools exist with parameters `latitude`/`longitude`, `query`/`pageNumber` and `product_variant_id`, and runs one `search_products` before any bind, printing the first 120 characters so we learn whether the store binding is per session.

- [ ] **Step 1: Write the failing tests**

```python
async def test_file_token_storage_roundtrip(tmp_path):     # set_tokens/get_tokens and set_client_info/get_client_info survive a new instance
async def test_callback_returns_code_and_state():          # GET http://127.0.0.1:<port>/callback?code=abc&state=xyz -> AuthorizationCodeResult(code="abc", state="xyz")
async def test_callback_rejects_error_param():             # ?error=access_denied -> raises
```

- [ ] **Step 2: Run** and expect FAIL.
- [ ] **Step 3: Implement `auth.py`, `cli.py`, `__main__.py` and the README run section.** Token files are written with the same atomic helper as storage; nothing token-related is ever printed.
- [ ] **Step 4: Run** the full suite and ruff. Expected: pass.
- [ ] **Step 5: Commit** `feat(part1): OAuth session, CLI and run instructions`.

### Task 8: Live login, smoke crawl, full crawl and verification

**Files:**
- Create (generated): `part1/output/zepto_search_results_<date>.csv`, `part1/output/coverage_<date>.json`, `part1/output/raw_samples/<date>/...`
- Modify: `PROGRESS.md`

- [ ] **Step 1: Login.** Run `uv run python -m zepto_crawl login`; Yash enters phone and OTP in the browser. Expected: tool list printed, `~/.zepto-crawl/tokens.json` exists.
- [ ] **Step 2: Check.** `uv run python -m zepto_crawl check`. Expected: the three tools with the expected parameters; the session-scope probe answer recorded in RESEARCH.md.
- [ ] **Step 3: Smoke.** `crawl --locality koramangala-5th-block --keyword "protein bar"`, then `export`. Expected: primary store `796c71f3-...`, 8–9 pages ending with an empty page, positions contiguous, brand "Max Protein" on RiteBite Max Protein rows.
- [ ] **Step 4: Resume test.** Start the full crawl, kill it mid-keyword, start it again. Expected: it continues from the next unsaved page with no refetch of saved pages (from the log).
- [ ] **Step 5: Full crawl** (about 75 minutes on the first run), then `export`. Expected: coverage lists 30 searches; any status other than `complete` is explained in its note.
- [ ] **Step 6: Verify.** CSV rows equal coverage rows; every `store_id` matches its locality's binding; no blank brand except rows with `unresolved` notes; Yash's storefront spot-check of Yelahanka `chips` and Koramangala `peanut butter` recorded against `duplicate_of_position`.
- [ ] **Step 7: Update `PROGRESS.md`** with what was verified and how, then commit the outputs: `feat(part1): first full Zepto crawl output`.
