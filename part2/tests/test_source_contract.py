"""Deterministic source fixtures, not a claim that a live crawl succeeded."""

import importlib.util
import json
from pathlib import Path

from peakfuel import db, quality


def source_module():
    path = Path(__file__).resolve().parents[2] / "relevant-docs" / "quickshelf_mock.py"
    spec = importlib.util.spec_from_file_location("quickshelf_fixture", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def source_sizes() -> list[int]:
    source = source_module()
    sizes = []
    for store in ("S01", "S04", "S10"):
        for keyword in ("protein bar", "dark chocolate", "matcha powder"):
            for day in ("2026-11-01", "2026-11-11"):
                rows = source.serp(store, keyword, day)
                for page in range(1, max(1, (len(rows) + 7) // 8) + 1):
                    body = {
                        "store_id": store,
                        "keyword": keyword,
                        "day": day,
                        "page": page,
                        "total": len(rows),
                        "has_next": page * 8 < len(rows),
                        "results": rows[(page - 1) * 8 : page * 8],
                    }
                    quality.validate_page(body, store, keyword, day, page)
                    sizes.append(len(json.dumps(body).encode()))
    return sizes


def test_actual_source_catalog_creates_1848_cells(tmp_path) -> None:
    source = source_module()
    stores = [
        {"store_id": s[0], "name": s[1], "city": s[2], "lat": s[3], "lng": s[4]}
        for s in source.STORES
    ]
    keywords = [
        {"keyword": k, "monthly_searches": v} for k, v in source.KEYWORDS.items()
    ]
    conn = db.connect(tmp_path / "scope.db")
    db.initialize(conn, stores, keywords, "2026-11-01", "2026-11-14", "http://test")
    assert db.status(conn)["coverage"] == {"missing": 1848}
    assert conn.execute("SELECT count(*) FROM stores").fetchone()[0] == 12
    assert (
        conn.execute("SELECT count(*) FROM cells WHERE store_id='S07'").fetchone()[0]
        == 0
    )


def test_source_fixtures_fit_validation_and_inline_storage() -> None:
    sizes = source_sizes()
    assert len(sizes) >= 30
    assert max(sizes) < 3000
