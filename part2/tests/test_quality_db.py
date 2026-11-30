import copy
import sqlite3

import pytest
from conftest import response

from peakfuel import db, quality


def test_validation_rejects_malformed_empty_and_bad_identity() -> None:
    body = response(total=0)
    del body["total"]
    with pytest.raises(ValueError):
        quality.validate_page(body, "S01", "protein bar", "2026-11-01", 1)
    for field, value in [("store_id", "S07"), ("has_next", False), ("total", True)]:
        bad = response()
        bad[field] = value
        with pytest.raises(ValueError):
            quality.validate_page(bad, "S01", "protein bar", "2026-11-01", 1)


def test_positions_prices_and_strict_types() -> None:
    for field, value in [("position", 2), ("price", -1), ("in_stock", 1), ("mrp", 1)]:
        bad = copy.deepcopy(response())
        bad["results"][0][field] = value
        with pytest.raises(ValueError):
            quality.validate_page(bad, "S01", "protein bar", "2026-11-01", 1)


def test_valid_empty_and_last_page() -> None:
    assert (
        quality.validate_page(
            response(total=0), "S01", "protein bar", "2026-11-01", 1
        ).total
        == 0
    )
    assert (
        len(
            quality.validate_page(
                response(2), "S01", "protein bar", "2026-11-01", 2
            ).results
        )
        == 2
    )


def test_catalog_alias_cells_atomic_ingest_and_resume(
    tmp_path, stores, keywords
) -> None:
    path = tmp_path / "crawl.db"
    conn = db.connect(path)
    db.initialize(conn, stores, keywords, "2026-11-01", "2026-11-02", "http://test")
    assert conn.execute("SELECT count(*) FROM cells").fetchone()[0] == 4
    assert (
        conn.execute("SELECT canonical_id FROM stores WHERE store_id='S07'").fetchone()[
            0
        ]
        == "S03"
    )
    cell = conn.execute(
        "SELECT id FROM cells WHERE store_id='S01' ORDER BY day"
    ).fetchone()[0]
    attempt = db.begin_attempt(conn, cell, 1, "/v1/search")
    db.finish_attempt(conn, attempt, 200, b"raw", None)
    page = quality.validate_page(response(), "S01", "protein bar", "2026-11-01", 1)
    db.accept(conn, cell, page, attempt)
    with pytest.raises(sqlite3.IntegrityError):
        db.accept(conn, cell, page, attempt)
    assert conn.execute("SELECT count(*) FROM placements").fetchone()[0] == 8
    running = db.begin_attempt(conn, cell, 2, "/v1/search")
    conn.close()
    conn = db.connect(path)
    db.resume(conn)
    assert (
        conn.execute("SELECT outcome FROM attempts WHERE id=?", (running,)).fetchone()[
            0
        ]
        == "interrupted"
    )
    assert db.page_budget(conn, cell, 2) == 1
    assert db.status(conn)["coverage"]["partial"] == 1
    assert (
        conn.execute(
            "SELECT state FROM pages WHERE cell_id=? AND page=1", (cell,)
        ).fetchone()[0]
        == "accepted"
    )


def test_cross_page_total_mismatch_rolls_back(tmp_path, stores, keywords) -> None:
    conn = db.connect(tmp_path / "a.db")
    db.initialize(conn, stores, keywords, "2026-11-01", "2026-11-01", "http://test")
    cell = 1
    for number, total in [(1, 10), (2, 11)]:
        attempt = db.begin_attempt(conn, cell, number, "/v1/search")
        db.finish_attempt(conn, attempt, 200, b"raw", None)
        page = quality.validate_page(
            response(number, total), "S01", "protein bar", "2026-11-01", number
        )
        if number == 1:
            db.accept(conn, cell, page, attempt)
        else:
            with pytest.raises(ValueError, match="total"):
                db.accept(conn, cell, page, attempt)
    assert conn.execute("SELECT count(*) FROM placements").fetchone()[0] == 8


def test_failed_normalization_is_atomic_and_raw_survives(
    tmp_path, stores, keywords
) -> None:
    conn = db.connect(tmp_path / "atomic.db")
    db.initialize(conn, stores[:1], keywords, "2026-11-01", "2026-11-01", "http://test")
    attempt = db.begin_attempt(conn, 1, 1, "/v1/search")
    db.finish_attempt(conn, attempt, 200, b"evidence", None)
    conn.executescript("""CREATE TRIGGER reject_second BEFORE INSERT ON placements
      WHEN NEW.position=2 BEGIN SELECT RAISE(ABORT,'disk-like failure'); END;""")
    with pytest.raises(sqlite3.IntegrityError):
        db.accept(
            conn,
            1,
            quality.validate_page(response(), "S01", "protein bar", "2026-11-01", 1),
            attempt,
        )
    assert conn.execute("SELECT count(*) FROM placements").fetchone()[0] == 0
    assert conn.execute("SELECT state FROM pages").fetchone()[0] == "running"
    assert conn.execute("SELECT body FROM attempts").fetchone()[0] == b"evidence"


def test_budget_exhaustion_after_crash_is_not_reset(tmp_path, stores, keywords) -> None:
    conn = db.connect(tmp_path / "budget.db")
    db.initialize(conn, stores[:1], keywords, "2026-11-01", "2026-11-01", "http://test")
    for _ in range(3):
        db.begin_attempt(conn, 1, 1, "/v1/search")
        db.resume(conn)
    assert db.page_budget(conn, 1, 1) == 3
