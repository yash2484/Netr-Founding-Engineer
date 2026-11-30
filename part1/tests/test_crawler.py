import json

import pytest
from fakes import (
    LOC_1,
    LOC_2,
    STORE_A,
    STORE_B,
    STORE_C,
    FakeZepto,
    details_text,
    pages_with_counts,
    search_text,
    serviceability_text,
)

from zepto_crawl.client import AuthError
from zepto_crawl.config import MAX_PAGES
from zepto_crawl.crawler import crawl, crawl_keyword, resolve_brands
from zepto_crawl.storage import Envelope, RawStore

pytestmark = pytest.mark.anyio

DATE = "2026-11-29"
KW = "protein bar"


def saved(store: RawStore, loc=LOC_1, kw=KW) -> list[int]:
    return [n for n, _ in store.saved_pages(DATE, loc.slug, kw)]


def pre_save(store: RawStore, page: int, text: str, terminal: bool = False, loc=LOC_1, kw=KW) -> None:
    store.write(
        store.page_path(DATE, loc.slug, kw, page),
        Envelope(
            tool="search_products",
            arguments={"query": kw, "pageNumber": page},
            fetched_at="2026-11-29T09:00:00Z",
            is_error=False,
            text=text,
            context={"terminal": terminal},
        ),
    )


def pre_bind(store: RawStore, store_id: str, loc=LOC_1) -> None:
    store.write(
        store.binding_path(DATE, loc.slug),
        Envelope(
            tool="get_location_serviceability",
            arguments={"latitude": loc.latitude, "longitude": loc.longitude},
            fetched_at="2026-11-29T09:00:00Z",
            is_error=False,
            text=serviceability_text(store_id),
        ),
    )


async def test_crawls_until_empty_and_saves_terminal_page(tmp_path):
    store = RawStore(tmp_path)
    fake = FakeZepto({LOC_1.slug: STORE_A}, {(STORE_A, KW): pages_with_counts(KW, "v", 10, 10, 4)})
    [outcome] = await crawl(fake, store, DATE, localities=(LOC_1,), keywords=(KW,))
    assert (outcome.status, outcome.pages, outcome.rows) == ("complete", 4, 24)
    assert saved(store) == [0, 1, 2, 3]
    assert store.read(store.page_path(DATE, LOC_1.slug, KW, 3)).context["terminal"] is True
    assert [a["pageNumber"] for a in fake.searches()] == [0, 1, 2, 3, 4]  # 4 = look-ahead past the empty page
    check = store.read(store.store_check_path(DATE, LOC_1.slug, KW))
    assert check.context["ok"] is True


async def test_empty_after_full_page_is_requeried(tmp_path):
    store = RawStore(tmp_path)
    fake = FakeZepto({LOC_1.slug: STORE_A}, {(STORE_A, KW): pages_with_counts(KW, "v", 10, 10, 3)})
    fake.bound = STORE_A
    pre_bind(store, STORE_A)
    fake.once.append(("search_products", lambda a: a["pageNumber"] == 1, search_text(KW, [])))
    outcome = await crawl_keyword(fake, store, DATE, LOC_1, KW, STORE_A)
    assert (outcome.status, outcome.rows) == ("complete", 23)
    assert [a["pageNumber"] for a in fake.searches()] == [0, 1, 1, 2, 3, 4]
    assert "re-query" in outcome.note


async def test_resume_skips_saved_pages(tmp_path):
    store = RawStore(tmp_path)
    pages = pages_with_counts(KW, "v", 10, 10, 4)
    pre_bind(store, STORE_A)
    pre_save(store, 0, pages[0])
    pre_save(store, 1, pages[1])
    fake = FakeZepto({LOC_1.slug: STORE_A}, {(STORE_A, KW): pages})
    outcome = await crawl_keyword(fake, store, DATE, LOC_1, KW, STORE_A)
    assert fake.searches()[0]["pageNumber"] == 2
    assert (outcome.status, outcome.rows) == ("complete", 24)


async def test_complete_search_makes_no_calls_on_resume(tmp_path):
    store = RawStore(tmp_path)
    pages = pages_with_counts(KW, "v", 10, 4)
    pre_bind(store, STORE_A)
    pre_save(store, 0, pages[0])
    pre_save(store, 1, pages[1])
    pre_save(store, 2, search_text(KW, []), terminal=True)
    fake = FakeZepto({LOC_1.slug: STORE_A}, {})
    outcome = await crawl_keyword(fake, store, DATE, LOC_1, KW, STORE_A)
    assert fake.calls == []
    assert (outcome.status, outcome.pages, outcome.rows) == ("complete", 3, 14)


async def test_resume_keeps_note_of_completed_search(tmp_path):
    store = RawStore(tmp_path)
    fake = FakeZepto({LOC_1.slug: STORE_A}, {(STORE_A, KW): pages_with_counts(KW, "v", 10, 4, 10, 2)})
    [first] = await crawl(fake, store, DATE, localities=(LOC_1,), keywords=(KW,))
    assert "short" in first.note
    [again] = await crawl(fake, store, DATE, localities=(LOC_1,), keywords=(KW,))
    assert again.note == first.note


async def test_rebinds_before_every_keyword(tmp_path):
    store = RawStore(tmp_path)
    fake = FakeZepto({LOC_1.slug: STORE_A}, {})
    await crawl(fake, store, DATE, localities=(LOC_1,), keywords=("chips", "paneer"))
    assert fake.count("get_location_serviceability") == 3
    assert store.binding_check_path(DATE, LOC_1.slug, "paneer").exists()


async def test_store_change_aborts_locality(tmp_path):
    store = RawStore(tmp_path)
    pre_bind(store, STORE_A, loc=LOC_1)
    fake = FakeZepto(
        {LOC_1.slug: STORE_B, LOC_2.slug: STORE_C},
        {(STORE_B, KW): pages_with_counts(KW, "b", 10), (STORE_C, KW): pages_with_counts(KW, "c", 3)},
    )
    outcomes = await crawl(fake, store, DATE, localities=(LOC_1, LOC_2), keywords=(KW,))
    by_loc = {o.locality_slug: o for o in outcomes}
    assert by_loc[LOC_1.slug].status == "failed"
    assert "store changed" in by_loc[LOC_1.slug].note
    assert by_loc[LOC_2.slug].status == "complete"
    assert saved(store, loc=LOC_1) == []
    assert len(fake.searches()) == 3  # only Yelahanka: 3 rows, the empty page, the look-ahead


async def test_unserviceable_location_fails_with_evidence(tmp_path):
    store = RawStore(tmp_path)
    fake = FakeZepto({LOC_1.slug: ""}, {})
    [outcome] = await crawl(fake, store, DATE, localities=(LOC_1,), keywords=(KW,))
    assert outcome.status == "failed"
    assert fake.searches() == []
    evidence = store.read(store.binding_check_path(DATE, LOC_1.slug, None))
    assert "does not deliver" in evidence.text


async def test_truncates_at_max_pages(tmp_path):
    store = RawStore(tmp_path)
    fake = FakeZepto(
        {LOC_1.slug: STORE_A}, {(STORE_A, KW): pages_with_counts(KW, "v", *([10] * (MAX_PAGES + 5)))}
    )
    [outcome] = await crawl(fake, store, DATE, localities=(LOC_1,), keywords=(KW,))
    assert outcome.status == "truncated"
    assert len(fake.searches()) == MAX_PAGES


async def test_parse_error_rebinds_and_retries_once(tmp_path):
    store = RawStore(tmp_path)
    pre_bind(store, STORE_A)
    fake = FakeZepto({LOC_1.slug: STORE_A}, {(STORE_A, KW): pages_with_counts(KW, "v", 4)})
    fake.once.append(("search_products", lambda a: a["pageNumber"] == 0, "Store not selected."))
    outcome = await crawl_keyword(fake, store, DATE, LOC_1, KW, STORE_A)
    assert outcome.status == "complete"
    assert fake.count("get_location_serviceability") == 2  # before the keyword, then after the bad reply
    assert [a["pageNumber"] for a in fake.searches()] == [0, 0, 1, 2]


async def test_brand_resolution_uses_cache(tmp_path):
    store = RawStore(tmp_path)
    store.write(
        store.catalog_path("v1"),
        Envelope(
            tool="get_product_details",
            arguments={"product_variant_id": "v1"},
            fetched_at="2026-11-28T09:00:00Z",
            is_error=False,
            text=details_text("v1", "Max Protein"),
        ),
    )
    fake = FakeZepto({}, {}, details={"v2": details_text("v2", "Yoga Bar"), "v3": details_text("v3", "Phab")})
    brands = await resolve_brands(fake, store, ["v3", "v1", "v2", "v2"])
    assert brands == {"v1": "Max Protein", "v2": "Yoga Bar", "v3": "Phab"}
    assert fake.count("get_product_details") == 2
    assert store.catalog_path("v3").exists()


async def test_auth_error_stops_crawl(tmp_path):
    store = RawStore(tmp_path)
    fake = FakeZepto(
        {LOC_1.slug: STORE_A},
        {
            (STORE_A, "chips"): pages_with_counts("chips", "c", 2),
            (STORE_A, "paneer"): pages_with_counts("paneer", "p", 2),
        },
    )
    fake.raise_auth_when = lambda tool, args: tool == "search_products" and args["query"] == "paneer"
    with pytest.raises(AuthError):
        await crawl(fake, store, DATE, localities=(LOC_1,), keywords=("chips", "paneer"))
    assert saved(store, kw="chips") == [0, 1]


async def test_outcomes_file_written(tmp_path):
    store = RawStore(tmp_path)
    fake = FakeZepto({LOC_1.slug: STORE_A}, {(STORE_A, KW): pages_with_counts(KW, "v", 3)})
    await crawl(fake, store, DATE, localities=(LOC_1,), keywords=(KW,))
    data = json.loads(store.outcomes_path(DATE).read_text(encoding="utf-8"))
    assert data == [
        {"locality_slug": LOC_1.slug, "keyword": KW, "status": "complete", "pages": 2, "rows": 3, "note": ""}
    ]


async def test_empty_page_mid_list_does_not_end_search(tmp_path):
    # Short pages mid-list were seen live (rows dropped after paging), so a page can come back empty mid-list.
    store = RawStore(tmp_path)
    fake = FakeZepto({LOC_1.slug: STORE_A}, {(STORE_A, KW): pages_with_counts(KW, "v", 10, 0, 6)})
    [outcome] = await crawl(fake, store, DATE, localities=(LOC_1,), keywords=(KW,))
    assert (outcome.status, outcome.rows) == ("complete", 16)
    assert [a["pageNumber"] for a in fake.searches()] == [0, 1, 1, 2, 3, 4]
    assert "page 1 came back empty but page 2 had results" in outcome.note
    assert saved(store) == [0, 1, 2, 3]


async def test_store_switch_during_search_fails_and_sets_pages_aside(tmp_path):
    store = RawStore(tmp_path)
    fake = FakeZepto(
        {LOC_1.slug: STORE_A},
        {
            (STORE_A, KW): pages_with_counts(KW, "v", 10, 10, 3),
            (STORE_B, KW): pages_with_counts(KW, "v", 10, 10, 3, store_tag="B"),
        },
    )

    def other_session_switches(tool, args):  # another session on the account picks a store after page 1
        if tool == "search_products" and args["pageNumber"] == 1:
            fake.bound = STORE_B

    fake.after_call = other_session_switches
    [outcome] = await crawl(fake, store, DATE, localities=(LOC_1,), keywords=(KW,))
    assert outcome.status == "failed"
    assert "store changed during the search" in outcome.note
    assert saved(store) == []  # mixed pages are set aside, so a rerun fetches the whole search again
    assert (store.locality_dir(DATE, LOC_1.slug) / "protein-bar.discarded-1" / "page_00.json").exists()
    assert store.read(store.store_check_path(DATE, LOC_1.slug, KW)).context["ok"] is False

    fake.after_call = None
    [again] = await crawl(fake, store, DATE, localities=(LOC_1,), keywords=(KW,))
    assert (again.status, again.rows) == ("complete", 23)


async def test_store_change_before_a_later_keyword_stops_the_rest(tmp_path):
    store = RawStore(tmp_path)
    fake = FakeZepto({LOC_1.slug: STORE_A}, {(STORE_A, "chips"): pages_with_counts("chips", "c", 2)})

    def zepto_remaps(tool, args):  # our coordinates map to another store once chips is done
        if tool == "search_products" and args["query"] == "chips" and args["pageNumber"] == 2:
            fake.stores[LOC_1.slug] = STORE_B

    fake.after_call = zepto_remaps
    outcomes = await crawl(fake, store, DATE, localities=(LOC_1,), keywords=("chips", "paneer", KW))
    assert [o.status for o in outcomes] == ["complete", "failed", "failed"]
    assert all("store changed" in o.note for o in outcomes[1:])
    assert {a["query"] for a in fake.searches()} == {"chips"}
