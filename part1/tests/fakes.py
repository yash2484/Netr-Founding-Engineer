"""A scripted stand-in for Zepto's MCP tools, speaking the same text formats as the real server."""

import json
from collections.abc import Callable
from typing import Any

from zepto_crawl.client import AuthError, ToolResponse
from zepto_crawl.config import Locality

STORE_A = "aaaaaaaa-0000-4000-8000-000000000001"
STORE_B = "bbbbbbbb-0000-4000-8000-000000000002"
STORE_C = "cccccccc-0000-4000-8000-000000000003"

LOC_1 = Locality("Koramangala 5th Block, 560095", "koramangala-5th-block", 12.9348429, 77.6189768)
LOC_2 = Locality("Yelahanka New Town, 560064", "yelahanka-new-town", 13.0978039, 77.5811889)


def serviceability_text(store_id: str) -> str:
    return (
        "✅ Zepto delivers to your location!\n\n"
        f"Primary store ID: {store_id}\nETA: 10 minutes\nStore Type: PRIMARY_STORE\nNightly Store: No\n\n\n"
        "Secondary Store ID: 00000000-0000-4000-8000-0000000000aa\nSecondary ETA: 10 minutes\n\n"
        "Tertiary Store ID: 00000000-0000-4000-8000-0000000000bb\nTertiary ETA: 10 minutes\n\n"
        "You can now search for products and place orders!\n\n"
        "This location has been linked to your current session for future requests."
    )


def search_text(query: str, variant_ids: list[str], store_tag: str = "") -> str:
    """store_tag gives a second store its own storeProductIds, as on the live server."""
    products = [
        {
            "id": v,
            "productVariantId": v,
            "storeProductId": f"sp-{store_tag}{v}",
            "cartProductId": v,
            "name": f"Product {v}",
            "price": 5000,
            "mrp": 6000,
            "imageUrl": "https://cdn.example/x.png",
            "packSize": "1 pc",
            "availableQuantity": 5,
            "isAd": False,
            "variantId": v,
        }
        for v in variant_ids
    ]
    return json.dumps({"products": products, "query": query, "totalCount": len(products)})


def details_text(variant_id: str, brand: str) -> str:
    return json.dumps({"productVariantId": variant_id, "brand": brand, "brandId": f"b-{brand}"})


def pages_with_counts(query: str, prefix: str, *counts: int, store_tag: str = "") -> list[str]:
    pages, k = [], 0
    for count in counts:
        pages.append(search_text(query, [f"{prefix}{k + i}" for i in range(count)], store_tag))
        k += count
    return pages


class FakeZepto:
    def __init__(
        self,
        stores: dict[str, str],
        pages: dict[tuple[str, str], list[str]],
        details: dict[str, str] | None = None,
    ) -> None:
        self.stores = stores  # locality slug -> store id ("" means unserviceable)
        self.coords = {
            (LOC_1.latitude, LOC_1.longitude): LOC_1.slug,
            (LOC_2.latitude, LOC_2.longitude): LOC_2.slug,
        }
        self.pages = pages  # (store id, query) -> page texts by pageNumber; past the end is an empty page
        self.details = details or {}
        self.once: list[tuple[str, Callable[[dict[str, Any]], bool], str]] = []
        self.raise_auth_when: Callable[[str, dict[str, Any]], bool] | None = None
        self.after_call: Callable[[str, dict[str, Any]], None] | None = None  # e.g. another session rebinds
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.bound: str | None = None

    def count(self, tool: str) -> int:
        return sum(1 for name, _ in self.calls if name == tool)

    def searches(self) -> list[dict[str, Any]]:
        return [args for name, args in self.calls if name == "search_products"]

    async def call(self, tool: str, arguments: dict[str, Any]) -> ToolResponse:
        try:
            return self._answer(tool, arguments)
        finally:
            if self.after_call:
                self.after_call(tool, arguments)

    def _row_in_bound_store(self, variant_id: str) -> dict[str, Any] | None:
        for (store_id, _), pages in self.pages.items():
            if store_id != self.bound:
                continue
            for page in pages:
                for row in json.loads(page)["products"]:
                    if row["productVariantId"] == variant_id:
                        return row
        return None

    def _answer(self, tool: str, arguments: dict[str, Any]) -> ToolResponse:
        self.calls.append((tool, dict(arguments)))
        if self.raise_auth_when and self.raise_auth_when(tool, arguments):
            raise AuthError("login expired")
        for i, (name, match, text) in enumerate(self.once):
            if name == tool and match(arguments):
                del self.once[i]
                return self._reply(text)
        if tool == "get_location_serviceability":
            store = self.stores[self.coords[(arguments["latitude"], arguments["longitude"])]]
            if not store:
                return self._reply("Sorry, Zepto does not deliver to this location yet.")
            self.bound = store
            return self._reply(serviceability_text(store))
        if tool == "search_products":
            if self.bound is None:
                return self._reply("Store not selected. Please call get_location_serviceability first.")
            pages = self.pages.get((self.bound, arguments["query"]), [])
            n = arguments.get("pageNumber", 0)
            return self._reply(pages[n] if n < len(pages) else search_text(arguments["query"], []))
        if tool == "get_product_details":
            # As on the live server: details follow the bound store (storeProductId); brand is catalog-wide.
            variant_id = arguments["product_variant_id"]
            row = self._row_in_bound_store(variant_id)
            known = self.details.get(variant_id)
            if row is None and known is None:
                return self._reply("Product not found.")
            data = json.loads(known) if known else {"productVariantId": variant_id}
            if row is not None:
                data["storeProductId"] = row["storeProductId"]
            return self._reply(json.dumps(data))
        raise AssertionError(f"unexpected tool {tool}")

    @staticmethod
    def _reply(payload: str) -> ToolResponse:
        """Reply the way the real server does (checked live 2026-11-29).

        search_products and get_product_details put their JSON in structured_content and send a
        readable summary (with ₹ prices) as the text block. Serviceability and errors are text only.
        """
        try:
            structured = json.loads(payload)
        except ValueError:
            structured = None
        text = payload if structured is None else "Found products: 1. Something - ₹78 (summary, not JSON)"
        return ToolResponse(
            text=text, is_error=False, structured_content=structured, fetched_at="2026-11-29T10:00:00Z"
        )
