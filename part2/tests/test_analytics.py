from typing import Any

import pytest
from conftest import response

from peakfuel import db, quality
from peakfuel.analytics import Analytics, Scope


def ingest(conn, cell: int, body: dict[str, Any]) -> None:
    page = quality.validate_page(
        body, body["store_id"], body["keyword"], body["day"], body["page"]
    )
    attempt = db.begin_attempt(conn, cell, body["page"], "/v1/search")
    import json

    db.finish_attempt(conn, attempt, 200, json.dumps(body).encode(), None)
    db.accept(conn, cell, page, attempt)


@pytest.mark.parametrize("depth", ["first_screen", "full_search"])
def test_matched_nonempty_to_genuine_empty_reports_measured_losses(
    tmp_path, stores, keywords, depth
) -> None:
    conn = db.connect(tmp_path / "empty-loss.db")
    db.initialize(conn, stores[:1], keywords, "2026-11-01", "2026-11-02", "http://test")
    ingest(conn, 1, response(total=8))
    empty = response(total=0)
    empty["day"] = "2026-11-02"
    ingest(conn, 2, empty)
    result = Analytics(conn).dashboard(Scope("2026-11-01", "2026-11-02", depth=depth))
    assert result["comparison"]["matched_cells"] == 1
    assert result["comparison"]["organic"]["presence_delta"] == -1
    assert len(result["losses"]) == 2
    for channel, old_count, weighted_loss in [
        ("organic", 6, 552000),
        ("sponsored", 2, 184000),
    ]:
        loss = next(row for row in result["losses"] if row["channel"] == channel)
        assert loss["store_id"] == "S01"
        assert loss["keyword"] == "protein bar"
        assert loss["previous"]["value"] == 1
        assert loss["current"] == {"value": None, "numerator": 0, "denominator": 0}
        assert loss["previous_count"] == old_count
        assert loss["current_count"] == 0
        assert loss["count_delta"] == -old_count
        assert loss["previous_presence"] == 1
        assert loss["current_presence"] == 0
        assert loss["presence_delta"] == -1
        assert loss["weighted_slot_loss"] == weighted_loss
    conn.close()


def test_weighted_channels_presence_coverage_and_evidence(tmp_path, stores) -> None:
    conn = db.connect(tmp_path / "a.db")
    db.initialize(
        conn,
        stores[:1],
        [
            {"keyword": "protein bar", "monthly_searches": 90},
            {"keyword": "matcha powder", "monthly_searches": 10},
        ],
        "2026-11-01",
        "2026-11-01",
        "http://test",
    )
    body = response(total=8, brand="Brawn")
    body["results"][1]["brand"] = "Peakfuel"
    ingest(conn, 1, body)
    empty = response(total=0)
    empty["keyword"] = "matcha powder"
    ingest(conn, 2, empty)
    service = Analytics(conn)
    result = service.dashboard(Scope("2026-11-01", "2026-11-01"))
    organic = result["visibility"]["organic"]
    assert organic["slot_share"]["numerator"] == 90
    assert organic["slot_share"]["denominator"] == 540
    assert organic["slot_share"]["value"] == pytest.approx(1 / 6)
    assert organic["presence"]["value"] == 0.9
    assert result["visibility"]["sponsored"]["slot_share"]["value"] == 0
    assert result["coverage"]["expected"] == 2
    assert result["coverage"]["first_screen_weight"]["value"] == 1
    for query in service.evidence(Scope("2026-11-01", "2026-11-01")):
        rows = conn.execute(query["sql"], query["params"]).fetchall()
        assert len(rows) == len(query["rows"])


def test_missing_null_partial_eligibility_and_cohort_comparison(
    tmp_path, stores, keywords
) -> None:
    conn = db.connect(tmp_path / "a.db")
    db.initialize(conn, stores[:2], keywords, "2026-11-01", "2026-11-02", "http://test")
    service = Analytics(conn)
    scope = Scope("2026-11-01", "2026-11-02")
    assert (
        service.dashboard(scope)["visibility"]["organic"]["slot_share"]["value"] is None
    )
    # S01 appears to fall from 100% to 0%; missing S03 must not dilute it.
    ingest(conn, 1, response())
    day2 = response(brand="Brawn")
    day2["day"] = "2026-11-02"
    ingest(conn, 2, day2)
    other = response(brand="Peakfuel", total=8)
    other["store_id"] = "S03"
    other["day"] = "2026-11-02"
    ingest(conn, 4, other)
    result = service.dashboard(scope)
    assert result["comparison"]["matched_cells"] == 1
    assert result["comparison"]["organic"]["slot_share_delta"] == -1
    assert result["losses"][0]["store_id"] == "S01"
    assert result["losses"][0]["channel"] == "organic"
    assert result["competitor_movement"][0]["brand"] == "Brawn"
    change = result["competitor_movement"][0]["slot_changes"][0]
    assert change["store_id"] == "S01"
    assert change["previous_brand"] == "Peakfuel"
    assert change["current_brand"] == "Brawn"
    assert change["from_day"] == "2026-11-01"
    assert change["to_day"] == "2026-11-02"
    full = service.dashboard(Scope("2026-11-01", "2026-11-02", depth="full_search"))
    assert full["comparison"]["matched_cells"] == 0
    assert full["visibility"]["organic"]["slot_share"]["value"] == 1
    assert result["daily_trend"][0]["coverage"]["first_screen_cells"] == 1


def test_stock_conflicts_unknown_absence_and_source_links(
    tmp_path, stores, keywords
) -> None:
    conn = db.connect(tmp_path / "a.db")
    db.initialize(conn, stores[:2], keywords, "2026-11-01", "2026-11-01", "http://test")
    body = response(total=8)
    body["results"][1]["product_id"] = "P1"
    body["results"][1]["in_stock"] = False
    ingest(conn, 1, body)
    result = Analytics(conn).dashboard(Scope("2026-11-01", "2026-11-01"))
    stock = result["stock"]
    conflict = next(
        r for r in stock if r["store_id"] == "S01" and r["product_id"] == "P1"
    )
    unknown = next(
        r for r in stock if r["store_id"] == "S03" and r["product_id"] == "P1"
    )
    assert conflict["state"] == "conflict"
    assert len(conflict["observations"]) == 2
    assert conflict["observations"][0]["attempt_id"] == 1
    assert unknown["state"] == "unknown"
    assert unknown["observations"] == []


def test_scope_filters_aliases_and_validation(tmp_path, stores, keywords) -> None:
    conn = db.connect(tmp_path / "a.db")
    db.initialize(conn, stores, keywords, "2026-11-01", "2026-11-01", "http://test")
    alias = Analytics(conn).dashboard(
        Scope("2026-11-01", "2026-11-01", stores=("S07",))
    )
    assert alias["coverage"]["expected"] == 1
    empty = Analytics(conn).dashboard(Scope("2026-11-01", "2026-11-01", city="Pune"))
    assert empty["coverage"]["expected"] == 0
    with pytest.raises(ValueError):
        Scope("2026-11-02", "2026-11-01")
    with pytest.raises(ValueError):
        Scope("2026-11-01", "2026-11-01", depth="bad")


def test_nonempty_keywords_use_volume_weighted_slot_denominators(
    tmp_path, stores
) -> None:
    conn = db.connect(tmp_path / "weighted.db")
    db.initialize(
        conn,
        stores[:1],
        [
            {"keyword": "protein bar", "monthly_searches": 90},
            {"keyword": "oats", "monthly_searches": 10},
        ],
        "2026-11-01",
        "2026-11-01",
        "http://test",
    )
    ingest(conn, 1, response(total=8))
    light = response(total=8, brand="Brawn")
    light["keyword"] = "oats"
    ingest(conn, 2, light)
    result = Analytics(conn).dashboard(Scope("2026-11-01", "2026-11-01"))
    assert result["visibility"]["organic"]["slot_share"] == {
        "value": 0.9,
        "numerator": 540,
        "denominator": 600,
    }
    assert result["visibility"]["sponsored"]["slot_share"] == {
        "value": 0.9,
        "numerator": 180,
        "denominator": 200,
    }


def test_genuine_empty_presence_is_zero_but_slot_share_undefined(
    tmp_path, stores, keywords
) -> None:
    conn = db.connect(tmp_path / "empty.db")
    db.initialize(conn, stores[:1], keywords, "2026-11-01", "2026-11-01", "http://test")
    ingest(conn, 1, response(total=0))
    service = Analytics(conn)
    result = service.dashboard(Scope("2026-11-01", "2026-11-01"))
    for channel in ("organic", "sponsored"):
        assert result["visibility"][channel]["slot_share"]["value"] is None
        assert result["visibility"][channel]["presence"]["value"] == 0
    result = service.dashboard(Scope("2026-10-31", "2026-11-01"))
    assert (
        result["daily_trend"][0]["visibility"]["organic"]["presence"]["value"] is None
    )
