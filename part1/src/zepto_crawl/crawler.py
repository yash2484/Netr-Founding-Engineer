"""Crawl loop: one locality at a time, store checked before every keyword, pages until empty.

Search rows never say which store served them, so the only proof that a search ran at the
store we claim is to bind the location and check the primary store ID right before it.
"""

import json
import logging
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from .client import ToolCallFailed, ToolResponse, Tools
from .config import (
    KEYWORDS,
    LOCALITIES,
    MAX_PAGES,
    PAGE_SIZE,
    TOOL_DETAILS,
    TOOL_SEARCH,
    TOOL_SERVICEABILITY,
    Locality,
)
from .parse import (
    ParseError,
    SearchPage,
    StoreBinding,
    parse_product_details,
    parse_search_page,
    parse_serviceability,
)
from .storage import Envelope, RawStore, write_text_atomic

log = logging.getLogger(__name__)

Status = Literal["complete", "truncated", "failed"]


class StoreChangedError(RuntimeError):
    """The location now maps to a different primary store than at the start of the run."""


@dataclass
class SearchOutcome:
    locality_slug: str
    keyword: str
    status: Status
    pages: int
    rows: int
    note: str = field(default="")


def _envelope(
    tool: str, arguments: dict[str, Any], response: ToolResponse, context: dict[str, Any]
) -> Envelope:
    return Envelope(
        tool=tool,
        arguments=arguments,
        fetched_at=response.fetched_at,
        is_error=response.is_error,
        text=response.text,
        structured_content=response.structured_content,
        context=context,
    )


def _row_count(envelope: Envelope) -> int:
    return len(parse_search_page(envelope.text, envelope.structured_content).products)


async def bind_store(
    tools: Tools, store: RawStore, run_date: str, loc: Locality, keyword: str | None = None
) -> StoreBinding:
    """Set the session's delivery location and check it still maps to the run's store.

    The reply is saved before parsing, so an unreadable or unserviceable reply leaves evidence.
    """
    arguments = {"latitude": loc.latitude, "longitude": loc.longitude}
    response = await tools.call(TOOL_SERVICEABILITY, arguments)
    envelope = _envelope(TOOL_SERVICEABILITY, arguments, response, {"locality": loc.name, "keyword": keyword})
    store.write(store.binding_check_path(run_date, loc.slug, keyword), envelope)
    binding = parse_serviceability(response.text)

    first = store.read(store.binding_path(run_date, loc.slug))
    if first is None:
        store.write(store.binding_path(run_date, loc.slug), envelope)
        log.info("%s bound to store %s", loc.slug, binding.primary)
        return binding
    expected = parse_serviceability(first.text).primary
    if binding.primary != expected:
        raise StoreChangedError(f"store changed: {expected} -> {binding.primary}")
    return binding


async def crawl_keyword(
    tools: Tools, store: RawStore, run_date: str, loc: Locality, keyword: str, expected_primary: str
) -> SearchOutcome:
    """Fetch every page of one search, resuming after the last saved page."""
    saved = store.saved_pages(run_date, loc.slug, keyword)
    rows = sum(_row_count(env) for _, env in saved)
    # Each saved page carries the notes so far, so they survive a stop and a resume.
    earlier_note = saved[-1][1].context.get("note", "") if saved else ""
    if saved and saved[-1][1].context.get("terminal") is True:
        return SearchOutcome(loc.slug, keyword, "complete", len(saved), rows, earlier_note)

    binding = await bind_store(tools, store, run_date, loc, keyword)
    if binding.primary != expected_primary:
        raise StoreChangedError(f"store changed: {expected_primary} -> {binding.primary}")

    notes: list[str] = [earlier_note] if earlier_note else []

    async def fetch(page: int) -> tuple[ToolResponse, SearchPage] | None:
        arguments = {"query": keyword, "pageNumber": page}
        for attempt in (1, 2):
            response = await tools.call(TOOL_SEARCH, arguments)
            try:
                return response, parse_search_page(response.text, response.structured_content)
            except ParseError as exc:
                if attempt == 1:
                    log.warning("%s/%s page %d unreadable (%s); re-binding", loc.slug, keyword, page, exc)
                    await bind_store(tools, store, run_date, loc, keyword)
                    continue
                context = {"locality": loc.name, "keyword": keyword, "page": page, "error": str(exc)}
                store.write(
                    store.failed_path(run_date, loc.slug, keyword, page),
                    _envelope(TOOL_SEARCH, arguments, response, context),
                )
        return None

    page = len(saved)
    prev_count = _row_count(saved[-1][1]) if saved else None
    while page < MAX_PAGES:
        fetched = await fetch(page)
        if fetched is None:
            return SearchOutcome(loc.slug, keyword, "failed", page, rows, f"page {page} unreadable twice")
        response, data = fetched

        # An empty page right after a full one (or as the very first page) may be a hiccup: ask once more.
        if not data.products and (page == 0 or prev_count == PAGE_SIZE):
            again = await fetch(page)
            if again is None:
                return SearchOutcome(loc.slug, keyword, "failed", page, rows, f"page {page} unreadable twice")
            response, data = again
            if data.products:
                notes.append(f"page {page} came back empty, re-query returned results")
            elif page == 0:
                notes.append("no results (confirmed by re-query)")

        terminal = not data.products
        if not terminal and prev_count is not None and prev_count < PAGE_SIZE:
            notes.append(f"page {page - 1} was short but more results followed")
        context = {
            "locality": loc.name,
            "keyword": keyword,
            "page": page,
            "store_id": binding.primary,
            "rows": len(data.products),
            "terminal": terminal,
            "note": "; ".join(notes),
        }
        store.write(
            store.page_path(run_date, loc.slug, keyword, page),
            _envelope(TOOL_SEARCH, {"query": keyword, "pageNumber": page}, response, context),
        )
        log.info("%s/%s page %d: %d rows", loc.slug, keyword, page, len(data.products))
        if terminal:
            return SearchOutcome(loc.slug, keyword, "complete", page + 1, rows, "; ".join(notes))
        rows += len(data.products)
        prev_count = len(data.products)
        page += 1

    notes.append(f"stopped at the {MAX_PAGES}-page cap")
    return SearchOutcome(loc.slug, keyword, "truncated", page, rows, "; ".join(notes))


async def resolve_brands(tools: Tools, store: RawStore, variant_ids: Iterable[str]) -> dict[str, str | None]:
    """Brand per variant, from the shared catalog cache or one get_product_details call each."""
    brands: dict[str, str | None] = {}
    for variant_id in sorted(set(variant_ids)):
        path = store.catalog_path(variant_id)
        cached = store.read(path)
        if cached is not None:
            try:
                brands[variant_id] = parse_product_details(cached.text, cached.structured_content).brand
                continue
            except ParseError:
                pass
        arguments = {"product_variant_id": variant_id}
        try:
            response = await tools.call(TOOL_DETAILS, arguments)
        except ToolCallFailed as exc:
            log.warning("details for %s failed: %s", variant_id, exc)
            brands[variant_id] = None
            continue
        store.write(path, _envelope(TOOL_DETAILS, arguments, response, {}))
        try:
            brands[variant_id] = parse_product_details(response.text, response.structured_content).brand
        except ParseError:
            brands[variant_id] = None
    return brands


def _saved_variant_ids(store: RawStore, run_date: str, loc: Locality, keywords: Sequence[str]) -> list[str]:
    ids: list[str] = []
    for keyword in keywords:
        for _, envelope in store.saved_pages(run_date, loc.slug, keyword):
            ids.extend(
                row.product_variant_id
                for row in parse_search_page(envelope.text, envelope.structured_content).products
            )
    return ids


def _record_outcomes(store: RawStore, run_date: str, outcomes: Sequence[SearchOutcome]) -> None:
    """Merge into outcomes.json, so a partial run (one locality, one keyword) keeps earlier entries."""
    path = store.outcomes_path(run_date)
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    if path.exists():
        for item in json.loads(path.read_text(encoding="utf-8")):
            merged[(item["locality_slug"], item["keyword"])] = item
    for outcome in outcomes:
        merged[(outcome.locality_slug, outcome.keyword)] = asdict(outcome)
    write_text_atomic(path, json.dumps(list(merged.values()), indent=2))


async def crawl(
    tools: Tools,
    store: RawStore,
    run_date: str,
    localities: Sequence[Locality] = LOCALITIES,
    keywords: Sequence[str] = KEYWORDS,
) -> list[SearchOutcome]:
    """Crawl every (locality, keyword). Login failures propagate; everything else is recorded."""
    outcomes: list[SearchOutcome] = []
    for loc in localities:
        local: list[SearchOutcome] = []
        try:
            binding = await bind_store(tools, store, run_date, loc)
        except (StoreChangedError, ParseError, ToolCallFailed) as exc:
            log.error("%s skipped: %s", loc.slug, exc)
            local = [SearchOutcome(loc.slug, kw, "failed", 0, 0, str(exc)) for kw in keywords]
        else:
            for i, keyword in enumerate(keywords):
                try:
                    local.append(await crawl_keyword(tools, store, run_date, loc, keyword, binding.primary))
                except StoreChangedError as exc:
                    log.error("%s stopped at %r: %s", loc.slug, keyword, exc)
                    local.extend(SearchOutcome(loc.slug, kw, "failed", 0, 0, str(exc)) for kw in keywords[i:])
                    break
                except (ToolCallFailed, ParseError) as exc:
                    local.append(SearchOutcome(loc.slug, keyword, "failed", 0, 0, str(exc)))
            await resolve_brands(tools, store, _saved_variant_ids(store, run_date, loc, keywords))
        outcomes.extend(local)
        _record_outcomes(store, run_date, local)
    return outcomes
