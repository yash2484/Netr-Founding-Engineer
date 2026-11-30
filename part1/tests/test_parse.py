import json

import pytest
from support import fixture

from zepto_crawl.parse import (
    ParseError,
    parse_product_details,
    parse_search_page,
    parse_serviceability,
)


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
    assert first.store_product_id.startswith("e92724d2")
    assert first.name == "RiteBite Max Protein 10g Protein Bar Choco Almond"
    assert first.pack_size == "1 pc (50 g)"
    assert (first.price, first.mrp, first.available_quantity, first.is_ad) == (7800, 8000, 12, False)


def test_parse_search_page_empty():
    assert parse_search_page(fixture("search_empty.json")).products == []


def test_parse_search_page_missing_field_raises():
    data = json.loads(fixture("search_kor_protein-bar_p0.json"))
    del data["products"][0]["availableQuantity"]
    with pytest.raises(ParseError):
        parse_search_page(json.dumps(data))


def test_parse_search_page_non_json_raises():
    with pytest.raises(ParseError):
        parse_search_page("Store not selected. Please call get_location_serviceability first.")


def test_parse_search_page_uses_structured_content():
    summary = 'Found 10 products for "protein bar":\n\n1. RiteBite Max Protein ... - ₹78 (1 pc (50 g))'
    page = parse_search_page(summary, json.loads(fixture("search_kor_protein-bar_p0.json")))
    assert len(page.products) == 10
    assert page.products[0].price == 7800


def test_parse_product_details_uses_structured_content():
    summary = "**RiteBite Max Protein 10g Protein Bar Choco Almond**\nBrand: Max Protein"
    info = parse_product_details(summary, json.loads(fixture("details_1fdab57d_kor.json")))
    assert info.brand == "Max Protein"


def test_parse_product_details():
    info = parse_product_details(fixture("details_1fdab57d_kor.json"))
    assert info.product_variant_id == "1fdab57d-5b36-400d-9e71-98728e53de84"
    assert (info.brand, info.brand_id) == ("Max Protein", "54c402c6-ab56-4557-8dcf-c806afbf6d6c")
    assert (info.category, info.subcategory) == ("Munchies", "Energy Bars")
    assert info.store_product_id == "e92724d2-2afa-4ad5-9999-937057d7e1aa"
