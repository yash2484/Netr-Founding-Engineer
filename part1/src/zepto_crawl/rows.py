"""Turn saved search pages into CSV rows, in the brief's column order plus audit columns."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .parse import SearchPage

# The brief's columns first, in its order; the rest let a reader trace each row back to the raw reply.
CSV_COLUMNS: tuple[str, ...] = (
    "locality",
    "keyword",
    "position",
    "product",
    "brand",
    "sponsored",
    "price",
    "in_stock",
    "units_available",
    "store_id",
    "crawled_at",
    "search_status",
    "page",
    "mrp",
    "pack_size",
    "product_variant_id",
    "store_product_id",
    "duplicate_of_position",
    "is_target_brand",
)


@dataclass(frozen=True)
class FetchedPage:
    """One saved search_products page and when it was fetched (UTC ISO 8601)."""

    page: int
    fetched_at: str
    data: SearchPage


def _rupees(paise: int) -> str:
    whole, part = divmod(paise, 100)
    return f"{whole}.{part:02d}"


def _yes_no(flag: bool) -> str:
    return "yes" if flag else "no"


def build_rows(
    locality: str,
    keyword: str,
    store_id: str,
    pages: Sequence[FetchedPage],
    brands: Mapping[str, str | None],
    target_brand: str,
    search_status: str = "",
) -> list[dict[str, str]]:
    """Build one CSV row per returned product, keeping repeats.

    Position counts the rows actually returned across pages (not page x 10), so a short page can
    never leave a gap. A variant seen earlier in the same search keeps its row and points back to
    its first position in duplicate_of_position. search_status repeats the search's coverage
    status on every row, so a row from an unfinished search never reads as a complete one.
    """
    target = target_brand.casefold()
    first_seen: dict[str, int] = {}
    rows: list[dict[str, str]] = []
    position = 0
    for fetched in sorted(pages, key=lambda p: p.page):
        for item in fetched.data.products:
            position += 1
            first = first_seen.setdefault(item.product_variant_id, position)
            brand = brands.get(item.product_variant_id) or ""
            rows.append(
                {
                    "locality": locality,
                    "keyword": keyword,
                    "position": str(position),
                    "product": item.name,
                    "brand": brand,
                    "sponsored": _yes_no(item.is_ad),
                    "price": _rupees(item.price),
                    "in_stock": _yes_no(item.available_quantity > 0),
                    "units_available": str(item.available_quantity),
                    "store_id": store_id,
                    "crawled_at": fetched.fetched_at,
                    "search_status": search_status,
                    "page": str(fetched.page),
                    "mrp": _rupees(item.mrp),
                    "pack_size": item.pack_size or "",
                    "product_variant_id": item.product_variant_id,
                    "store_product_id": item.store_product_id,
                    "duplicate_of_position": "" if first == position else str(first),
                    "is_target_brand": _yes_no(bool(brand) and brand.casefold() == target),
                }
            )
    return rows
