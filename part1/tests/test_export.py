import csv
import json

import pytest
from fakes import LOC_1, LOC_2, STORE_A, STORE_C, FakeZepto, details_text, pages_with_counts

from zepto_crawl.crawler import crawl
from zepto_crawl.export import export_run
from zepto_crawl.rows import CSV_COLUMNS
from zepto_crawl.storage import RawStore

pytestmark = pytest.mark.anyio

DATE = "2026-11-29"
KW = "protein bar"
LOCS = (LOC_1, LOC_2)


async def crawled(tmp_path) -> RawStore:
    store = RawStore(tmp_path / "data")
    fake = FakeZepto(
        {LOC_1.slug: STORE_A, LOC_2.slug: STORE_C},
        {
            (STORE_A, KW): pages_with_counts(KW, "a", 10, 3),
            (STORE_C, KW): pages_with_counts(KW, "c", 4),
            (STORE_A, "chips"): pages_with_counts("chips", "x", 2),
        },
        details={
            "a0": details_text("a0", "Max Protein"),
            "a11": details_text("a11", "Max Protein"),
            "c1": details_text("c1", "Yoga Bar"),
        },
    )
    await crawl(fake, store, DATE, localities=LOCS, keywords=(KW, "chips"))
    return store


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        return reader.fieldnames, list(reader)


def coverage(summary) -> dict:
    return json.loads(summary.coverage_path.read_text(encoding="utf-8"))


def entry(cov: dict, loc, keyword: str) -> dict:
    return next(s for s in cov["searches"] if s["locality_slug"] == loc.slug and s["keyword"] == keyword)


async def test_csv_header_is_csv_columns(tmp_path):
    summary = export_run(await crawled(tmp_path), DATE, tmp_path / "out", LOCS, (KW, "chips"))
    header, _ = read_csv(summary.csv_path)
    assert header == list(CSV_COLUMNS)
    assert summary.csv_path.name == f"zepto_search_results_{DATE}.csv"


async def test_store_id_comes_from_binding(tmp_path):
    summary = export_run(await crawled(tmp_path), DATE, tmp_path / "out", LOCS, (KW, "chips"))
    _, rows = read_csv(summary.csv_path)
    assert {r["store_id"] for r in rows if r["locality"] == LOC_1.name} == {STORE_A}
    assert {r["store_id"] for r in rows if r["locality"] == LOC_2.name} == {STORE_C}
    assert entry(coverage(summary), LOC_1, KW)["binding_check_ok"] is True
    assert entry(coverage(summary), LOC_1, KW)["end_store_check_ok"] is True


async def test_missing_search_reported_not_zero(tmp_path):
    summary = export_run(await crawled(tmp_path), DATE, tmp_path / "out", LOCS, (KW, "chips", "paneer"))
    cov = coverage(summary)
    assert entry(cov, LOC_1, "paneer")["status"] == "missing"
    assert entry(cov, LOC_1, "paneer")["rows"] is None
    # crawled and genuinely empty is not the same as never measured
    assert (entry(cov, LOC_2, "chips")["status"], entry(cov, LOC_2, "chips")["rows"]) == ("complete", 0)
    _, rows = read_csv(summary.csv_path)
    assert not any(r["keyword"] == "paneer" for r in rows)
    assert (summary.searches_complete, summary.searches_total) == (4, 6)


async def test_coverage_rows_match_csv(tmp_path):
    summary = export_run(await crawled(tmp_path), DATE, tmp_path / "out", LOCS, (KW, "chips"))
    _, rows = read_csv(summary.csv_path)
    cov = coverage(summary)
    assert len(rows) == summary.rows == cov["totals"]["rows"] == 19
    assert sum(s["rows"] or 0 for s in cov["searches"]) == 19


async def test_target_brand_summary(tmp_path):
    summary = export_run(await crawled(tmp_path), DATE, tmp_path / "out", LOCS, (KW, "chips"))
    target = coverage(summary)["target_brand"]
    assert (target["name"], target["rows"]) == ("Max Protein", 2)
    [search] = target["searches"]
    assert (search["locality_slug"], search["keyword"], search["best_position"]) == (LOC_1.slug, KW, 1)
    assert (search["in_positions_1_8"], search["in_positions_1_20"]) == (1, 2)
    _, rows = read_csv(summary.csv_path)
    first = rows[0]
    assert (first["brand"], first["is_target_brand"]) == ("Max Protein", "yes")


async def test_raw_samples_copied(tmp_path):
    out = tmp_path / "out"
    export_run(await crawled(tmp_path), DATE, out, LOCS, (KW, "chips"))
    base = out / "raw_samples" / DATE
    for loc in LOCS:
        assert (base / loc.slug / "binding.json").exists()
        assert (base / loc.slug / "protein-bar" / "page_00.json").exists()
    assert (
        base / LOC_1.slug / "protein-bar" / "page_02.json"
    ).exists()  # the empty page that ended the search
    assert (base / "catalog" / "a0.json").exists()


async def test_csv_rows_carry_search_status(tmp_path):
    store = await crawled(tmp_path)
    store.page_path(DATE, LOC_1.slug, KW, 2).unlink()  # as if killed before the terminal page was saved
    summary = export_run(store, DATE, tmp_path / "out", LOCS, (KW, "chips"))
    _, rows = read_csv(summary.csv_path)
    status = {(r["locality"], r["keyword"]): r["search_status"] for r in rows}
    assert status[(LOC_1.name, KW)] == "incomplete"
    assert status[(LOC_2.name, KW)] == "complete"


async def test_coverage_states_what_the_data_cannot_show(tmp_path):
    summary = export_run(await crawled(tmp_path), DATE, tmp_path / "out", LOCS, (KW, "chips"))
    caveats = " ".join(coverage(summary)["caveats"])
    assert "isAd" in caveats
    assert "out-of-stock" in caveats
