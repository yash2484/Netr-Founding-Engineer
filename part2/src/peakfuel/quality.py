"""Strict source boundaries. Invalid responses cannot become measurements."""

from datetime import date
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

Text = Annotated[str, Field(min_length=1)]


class SourceModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class Store(SourceModel):
    store_id: Text
    name: Text
    city: Text
    lat: Annotated[float, Field(ge=-90, le=90)]
    lng: Annotated[float, Field(ge=-180, le=180)]


class Keyword(SourceModel):
    keyword: Text
    monthly_searches: Annotated[int, Field(gt=0)]


class Stores(SourceModel):
    stores: Annotated[list[Store], Field(min_length=1)]

    @model_validator(mode="after")
    def unique_stores(self) -> "Stores":
        ids = {s.store_id for s in self.stores}
        if len(ids) != len(self.stores):
            raise ValueError("duplicate store")
        if "S07" in ids and "S03" not in ids:
            raise ValueError("alias target absent")
        return self


class Keywords(SourceModel):
    keywords: Annotated[list[Keyword], Field(min_length=1)]

    @model_validator(mode="after")
    def unique_keywords(self) -> "Keywords":
        if len({k.keyword for k in self.keywords}) != len(self.keywords):
            raise ValueError("duplicate keyword")
        return self


class Placement(SourceModel):
    position: Annotated[int, Field(ge=1, le=24)]
    product_id: Text
    title: Text
    brand: Text
    price: Annotated[float, Field(ge=0)]
    mrp: Annotated[float, Field(ge=0)]
    in_stock: bool
    sponsored: bool

    @model_validator(mode="after")
    def price_order(self) -> "Placement":
        if self.price > self.mrp:
            raise ValueError("price exceeds mrp")
        return self


class Page(SourceModel):
    store_id: Text
    keyword: Text
    day: str
    page: Annotated[int, Field(ge=1, le=3)]
    total: Annotated[int, Field(ge=0, le=24)]
    has_next: bool
    results: list[Placement]


def validate_page(body: Any, store: str, keyword: str, day: str, page: int) -> Page:
    result = Page.model_validate(body)
    date.fromisoformat(result.day)
    if (result.store_id, result.keyword, result.day, result.page) != (
        store,
        keyword,
        day,
        page,
    ):
        raise ValueError("source identity mismatch")
    if page > max(1, (result.total + 7) // 8):
        raise ValueError("page beyond total")
    positions = list(range((page - 1) * 8 + 1, min(page * 8, result.total) + 1))
    if [row.position for row in result.results] != positions:
        raise ValueError("positions must be contiguous and match total")
    if result.has_next != (page * 8 < result.total):
        raise ValueError("pagination contradicts total")
    return result
