"""Parse the three MCP tool responses the crawler uses into typed models.

Any shape we do not recognise raises ParseError, so a format change fails loudly instead of
producing blank store IDs or silently missing columns.
"""

import re
from typing import Any, TypeVar

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class ParseError(ValueError):
    """A tool response did not have the shape the crawler relies on."""


class _Model(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore", frozen=True)


class StoreBinding(_Model):
    primary: str
    secondary: str | None = None
    tertiary: str | None = None


class SearchRow(_Model):
    product_variant_id: str = Field(alias="productVariantId")
    store_product_id: str = Field(alias="storeProductId")
    name: str
    price: int
    mrp: int
    pack_size: str | None = Field(alias="packSize")
    available_quantity: int = Field(alias="availableQuantity")
    is_ad: bool = Field(alias="isAd")


class SearchPage(_Model):
    query: str
    total_count: int = Field(alias="totalCount")
    products: list[SearchRow]


class ProductInfo(_Model):
    product_variant_id: str = Field(alias="productVariantId")
    brand: str | None = None
    brand_id: str | None = Field(default=None, alias="brandId")
    store_product_id: str | None = Field(default=None, alias="storeProductId")  # follows the bound store
    category: str | None = None
    subcategory: str | None = None


_UUID = r"([0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12})"
_PRIMARY = re.compile(rf"Primary store ID:\s*{_UUID}", re.IGNORECASE)
_SECONDARY = re.compile(rf"Secondary store ID:\s*{_UUID}", re.IGNORECASE)
_TERTIARY = re.compile(rf"Tertiary store ID:\s*{_UUID}", re.IGNORECASE)

M = TypeVar("M", bound=BaseModel)


def parse_serviceability(text: str) -> StoreBinding:
    """Read the store IDs out of get_location_serviceability's formatted text reply."""
    primary = _PRIMARY.search(text)
    if primary is None:
        raise ParseError(f"no primary store ID in serviceability reply: {text[:200]!r}")

    def optional(pattern: re.Pattern[str]) -> str | None:
        match = pattern.search(text)
        return match.group(1).lower() if match else None

    return StoreBinding(
        primary=primary.group(1).lower(), secondary=optional(_SECONDARY), tertiary=optional(_TERTIARY)
    )


def _validate(model: type[M], text: str, structured: Any, what: str) -> M:
    try:
        if structured is not None:
            return model.model_validate(structured)
        return model.model_validate_json(text)
    except ValidationError as exc:
        first = exc.errors()[0]
        raise ParseError(
            f"{what}: {exc.error_count()} problem(s), first at {first['loc']}: {first['msg']}; "
            f"reply starts {text[:120]!r}"
        ) from exc


def parse_search_page(text: str, structured: Any = None) -> SearchPage:
    """Parse one search_products page.

    The server sends the JSON as structured_content and a readable summary as text, so the
    structured part wins; text is only parsed when no structured part came back.
    """
    return _validate(SearchPage, text, structured, "search_products")


def parse_product_details(text: str, structured: Any = None) -> ProductInfo:
    """Parse get_product_details, keeping only the catalog fields the crawler needs."""
    return _validate(ProductInfo, text, structured, "get_product_details")
