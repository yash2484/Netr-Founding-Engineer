"""Rebuild the deliverables from the raw replies on disk: CSV, coverage report and raw samples.

Everything here is derived from saved replies, so any number in the CSV can be traced back to a
file under data/. A search that was never measured is reported as missing, never as zero rows.
"""

import csv
import json
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import KEYWORDS, LOCALITIES, TARGET_BRAND, Locality
from .parse import ParseError, parse_product_details, parse_search_page, parse_serviceability
from .rows import CSV_COLUMNS, FetchedPage, build_rows
from .storage import Envelope, RawStore, write_text_atomic

SAMPLE_KEYWORD = "protein bar"


@dataclass(frozen=True)
class ExportSummary:
    csv_path: Path
    coverage_path: Path
    rows: int
    searches_complete: int
    searches_total: int


def _primary(envelope: Envelope | None) -> str | None:
    if envelope is None:
        return None
    try:
        return parse_serviceability(envelope.text).primary
    except ParseError:
        return None


# What the MCP data cannot show; stated here so the numbers are not read as more than they are.
CAVEATS = (
    "sponsored is Zepto's isAd flag as the MCP returns it. Whether the MCP marks sponsored slots at all "
    "is unverified until a storefront spot-check, so sponsored = no is not proof of no ads.",
    "MCP search results appear to leave out out-of-stock products, so in_stock is almost always yes. "
    "Stock-outs are unmeasured here, not zero.",
)


def _brand_from_catalog(store: RawStore, variant_id: str) -> str | None:
    envelope = store.read(store.catalog_path(variant_id))
    if envelope is None:
        return None
    try:
        return parse_product_details(envelope.text, envelope.structured_content).brand
    except ParseError:
        return None


def _load_outcomes(store: RawStore, run_date: str) -> dict[tuple[str, str], dict[str, Any]]:
    path = store.outcomes_path(run_date)
    if not path.exists():
        return {}
    return {(o["locality_slug"], o["keyword"]): o for o in json.loads(path.read_text(encoding="utf-8"))}


def _status(saved: list[tuple[int, Envelope]], outcome: dict[str, Any] | None) -> str:
    if saved and saved[-1][1].context.get("terminal") is True:
        return "complete"
    if outcome is not None and outcome["status"] in ("truncated", "failed"):
        return outcome["status"]
    return "incomplete" if saved else "missing"


def export_run(
    store: RawStore,
    run_date: str,
    out_dir: Path,
    localities: Sequence[Locality] = LOCALITIES,
    keywords: Sequence[str] = KEYWORDS,
    target_brand: str = TARGET_BRAND,
) -> ExportSummary:
    out_dir.mkdir(parents=True, exist_ok=True)
    outcomes = _load_outcomes(store, run_date)
    all_rows: list[dict[str, str]] = []
    searches: list[dict[str, Any]] = []
    brand_cache: dict[str, str | None] = {}

    for loc in localities:
        store_id = _primary(store.read(store.binding_path(run_date, loc.slug))) or ""
        for keyword in keywords:
            saved = store.saved_pages(run_date, loc.slug, keyword)
            pages = [
                FetchedPage(n, env.fetched_at, parse_search_page(env.text, env.structured_content))
                for n, env in saved
            ]
            for page in pages:
                for item in page.data.products:
                    if item.product_variant_id not in brand_cache:
                        brand_cache[item.product_variant_id] = _brand_from_catalog(
                            store, item.product_variant_id
                        )
            outcome = outcomes.get((loc.slug, keyword))
            status = _status(saved, outcome)
            rows = build_rows(
                loc.name, keyword, store_id, pages, brand_cache, target_brand, search_status=status
            )
            all_rows.extend(rows)

            check = _primary(store.read(store.binding_check_path(run_date, loc.slug, keyword)))
            end_check = store.read(store.store_check_path(run_date, loc.slug, keyword))
            fetched = [env.fetched_at for _, env in saved]
            searches.append(
                {
                    "locality": loc.name,
                    "locality_slug": loc.slug,
                    "keyword": keyword,
                    "status": status,
                    "pages": len(saved),
                    "rows": len(rows) if saved else None,
                    "store_id": store_id or None,
                    # Before the search: our coordinates still map to the run's store.
                    "binding_check_ok": None if check is None else check == store_id,
                    # After the search: the account was still bound to that store (null: not checked).
                    "end_store_check_ok": None if end_check is None else end_check.context.get("ok"),
                    "first_crawled_at": min(fetched) if fetched else None,
                    "last_crawled_at": max(fetched) if fetched else None,
                    "note": (outcome or {}).get("note", ""),
                }
            )

    csv_path = out_dir / f"zepto_search_results_{run_date}.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(CSV_COLUMNS))
        writer.writeheader()
        writer.writerows(all_rows)

    target_rows = [r for r in all_rows if r["is_target_brand"] == "yes"]
    by_search: dict[tuple[str, str], list[int]] = {}
    for row in target_rows:
        slug = next(loc.slug for loc in localities if loc.name == row["locality"])
        by_search.setdefault((slug, row["keyword"]), []).append(int(row["position"]))
    statuses = [s["status"] for s in searches]
    variants = {r["product_variant_id"] for r in all_rows}
    coverage = {
        "run_date": run_date,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "totals": {
            "searches": len(searches),
            **{
                name: statuses.count(name)
                for name in ("complete", "truncated", "failed", "incomplete", "missing")
            },
            "rows": len(all_rows),
            "sponsored_rows": sum(r["sponsored"] == "yes" for r in all_rows),
            "duplicate_rows": sum(bool(r["duplicate_of_position"]) for r in all_rows),
            "variants": len(variants),
            "variants_without_brand": sum(1 for v in variants if not brand_cache.get(v)),
        },
        "caveats": list(CAVEATS),
        "searches": searches,
        "target_brand": {
            "name": target_brand,
            "rows": len(target_rows),
            "searches": [
                {
                    "locality_slug": slug,
                    "keyword": keyword,
                    "best_position": min(positions),
                    "in_positions_1_8": sum(p <= 8 for p in positions),
                    "in_positions_1_20": sum(p <= 20 for p in positions),
                    "rows": len(positions),
                }
                for (slug, keyword), positions in by_search.items()
            ],
        },
    }
    coverage_path = out_dir / f"coverage_{run_date}.json"
    write_text_atomic(coverage_path, json.dumps(coverage, indent=2))

    _copy_samples(store, run_date, out_dir / "raw_samples" / run_date, localities, target_rows)
    return ExportSummary(
        csv_path=csv_path,
        coverage_path=coverage_path,
        rows=len(all_rows),
        searches_complete=statuses.count("complete"),
        searches_total=len(searches),
    )


def _copy_samples(
    store: RawStore,
    run_date: str,
    dest: Path,
    localities: Sequence[Locality],
    target_rows: list[dict[str, str]],
) -> None:
    """A few raw replies for reviewers: each binding, the first and last protein bar page, one product."""

    def copy(src: Path, relative: str) -> None:
        if src.exists():
            target = dest / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)

    for loc in localities:
        copy(store.binding_path(run_date, loc.slug), f"{loc.slug}/binding.json")
        saved = store.saved_pages(run_date, loc.slug, SAMPLE_KEYWORD)
        for n in {0, len(saved) - 1} if saved else set():
            path = store.page_path(run_date, loc.slug, SAMPLE_KEYWORD, n)
            copy(path, f"{loc.slug}/{path.parent.name}/{path.name}")
    if target_rows:
        variant_id = target_rows[0]["product_variant_id"]
        copy(store.catalog_path(variant_id), f"catalog/{variant_id}.json")
