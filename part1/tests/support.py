"""Shared test helpers."""

from pathlib import Path

from zepto_crawl.parse import SearchPage, SearchRow

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def make_row(
    variant_id: str,
    *,
    price: int = 5000,
    mrp: int = 6000,
    quantity: int = 5,
    is_ad: bool = False,
    name: str | None = None,
) -> SearchRow:
    return SearchRow(
        product_variant_id=variant_id,
        store_product_id=f"sp-{variant_id}",
        name=name or f"Product {variant_id}",
        price=price,
        mrp=mrp,
        pack_size="1 pc",
        available_quantity=quantity,
        is_ad=is_ad,
    )


def make_page(rows: list[SearchRow], query: str = "protein bar") -> SearchPage:
    return SearchPage(query=query, total_count=len(rows), products=rows)
