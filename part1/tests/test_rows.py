from support import fixture, make_page, make_row

from zepto_crawl.parse import parse_search_page
from zepto_crawl.rows import CSV_COLUMNS, FetchedPage, build_rows

LOC = "Koramangala 5th Block, 560095"


def pages_of(*counts: int) -> list[FetchedPage]:
    pages, k = [], 0
    for page, count in enumerate(counts):
        rows = [make_row(f"v{k + i}") for i in range(count)]
        k += count
        pages.append(FetchedPage(page=page, fetched_at=f"2026-11-29T10:00:0{page}Z", data=make_page(rows)))
    return pages


def build(pages, brands=None, target="Max Protein"):
    return build_rows(LOC, "protein bar", "store-1", pages, brands or {}, target)


def test_positions_are_cumulative_across_pages():
    rows = build(list(reversed(pages_of(10, 4))))  # input order must not matter
    assert [r["position"] for r in rows] == [str(i) for i in range(1, 15)]
    assert rows[10]["page"] == "1"
    assert rows[10]["crawled_at"] == "2026-11-29T10:00:01Z"
    assert (rows[0]["locality"], rows[0]["keyword"], rows[0]["store_id"]) == (LOC, "protein bar", "store-1")


def test_short_middle_page_does_not_skip_positions():
    rows = build(pages_of(9, 10))
    assert [r["position"] for r in rows] == [str(i) for i in range(1, 20)]


def test_duplicate_kept_and_flagged():
    page = FetchedPage(0, "t", parse_search_page(fixture("search_kor_peanut-butter_p0.json")))
    rows = build([page])
    assert len(rows) == 10
    assert rows[9]["product_variant_id"] == rows[5]["product_variant_id"]
    assert rows[9]["duplicate_of_position"] == "6"
    assert rows[5]["duplicate_of_position"] == ""


def test_price_and_mrp_in_rupees():
    page = FetchedPage(0, "t", parse_search_page(fixture("search_kor_protein-bar_p0.json")))
    first = build([page])[0]
    assert (first["price"], first["mrp"]) == ("78.00", "80.00")
    assert first["product"] == "RiteBite Max Protein 10g Protein Bar Choco Almond"
    assert first["pack_size"] == "1 pc (50 g)"


def test_sponsored_and_stock_flags():
    rows = [make_row("a", quantity=12), make_row("b", quantity=0), make_row("c", is_ad=True)]
    out = build([FetchedPage(0, "t", make_page(rows))])
    assert (out[0]["sponsored"], out[0]["in_stock"], out[0]["units_available"]) == ("no", "yes", "12")
    assert (out[1]["in_stock"], out[1]["units_available"]) == ("no", "0")
    assert out[2]["sponsored"] == "yes"


def test_missing_brand_is_blank():
    out = build(pages_of(1))
    assert (out[0]["brand"], out[0]["is_target_brand"]) == ("", "no")


def test_target_brand_match_is_case_insensitive():
    out = build(pages_of(2), brands={"v0": "max protein", "v1": "Yoga Bar"})
    assert (out[0]["brand"], out[0]["is_target_brand"]) == ("max protein", "yes")
    assert out[1]["is_target_brand"] == "no"


def test_row_keys_follow_csv_columns():
    assert list(build(pages_of(1))[0]) == list(CSV_COLUMNS)
