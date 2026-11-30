from typing import Any

import pytest


def response(page: int = 1, total: int = 10, brand: str = "Peakfuel") -> dict[str, Any]:
    return {
        "store_id": "S01",
        "keyword": "protein bar",
        "day": "2026-11-01",
        "page": page,
        "total": total,
        "has_next": page * 8 < total,
        "results": [
            {
                "position": p,
                "product_id": f"P{p}",
                "title": f"Bar {p}",
                "brand": brand,
                "price": 80,
                "mrp": 100,
                "in_stock": True,
                "sponsored": p in (1, 5),
            }
            for p in range((page - 1) * 8 + 1, min(page * 8, total) + 1)
        ],
    }


@pytest.fixture
def stores() -> list[dict[str, Any]]:
    return [
        {"store_id": s, "name": s, "city": "Bengaluru", "lat": 12.9, "lng": 77.6}
        for s in ("S01", "S03", "S07")
    ]


@pytest.fixture
def keywords() -> list[dict[str, Any]]:
    return [{"keyword": "protein bar", "monthly_searches": 92000}]
