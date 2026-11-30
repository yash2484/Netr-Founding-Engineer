"""The sole metric owner. Ratios expose their weighted inputs and source SQL."""

import sqlite3
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Literal

Row = dict[str, Any]
Depth = Literal["first_screen", "full_search"]


@dataclass(frozen=True)
class Scope:
    start: str
    end: str
    city: str | None = None
    stores: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    depth: Depth = "first_screen"

    def __post_init__(self) -> None:
        if date.fromisoformat(self.start) > date.fromisoformat(self.end):
            raise ValueError("scope start must precede end")
        if self.depth not in ("first_screen", "full_search"):
            raise ValueError("unknown depth")


def ratio(numerator: float, denominator: float) -> Row:
    return {
        "value": numerator / denominator if denominator else None,
        "numerator": numerator,
        "denominator": denominator,
    }


def coverage(rows: list[Row]) -> Row:
    states: dict[str, int] = {}
    for row in rows:
        states[row["status"]] = states.get(row["status"], 0) + 1
    total = sum(r["monthly_searches"] for r in rows)
    return {
        "expected": len(rows),
        "states": states,
        "first_screen_cells": sum(r["first_screen"] for r in rows),
        "full_search_cells": sum(r["full_search"] for r in rows),
        "first_screen_weight": ratio(
            sum(r["monthly_searches"] for r in rows if r["first_screen"]), total
        ),
        "full_search_weight": ratio(
            sum(r["monthly_searches"] for r in rows if r["full_search"]), total
        ),
    }


def visibility(rows: list[Row], depth: Depth, evidence: Row) -> Row:
    eligible = [r for r in rows if r[depth]]
    weight = sum(r["monthly_searches"] for r in eligible)
    result: Row = {}
    for channel in ("organic", "sponsored"):
        numerator = sum(
            r["monthly_searches"] * r[channel + "_target"] for r in eligible
        )
        denominator = sum(
            r["monthly_searches"] * r[channel + "_slots"] for r in eligible
        )
        presence = sum(
            r["monthly_searches"] for r in eligible if r[channel + "_target"] > 0
        )
        result[channel] = {
            "slot_share": ratio(numerator, denominator),
            "presence": ratio(presence, weight),
            "eligible_cells": len(eligible),
            "evidence": evidence,
        }
    return result


class Analytics:
    def __init__(self, source: sqlite3.Connection | str | Path) -> None:
        self.owns_connection = not isinstance(source, sqlite3.Connection)
        self.conn = (
            source
            if isinstance(source, sqlite3.Connection)
            else sqlite3.connect(Path(source).resolve().as_uri() + "?mode=ro", uri=True)
        )
        self.conn.row_factory = sqlite3.Row

    def close(self) -> None:
        if self.owns_connection:
            self.conn.close()

    def _where(self, scope: Scope) -> tuple[str, list[Any]]:
        clauses = ["c.day BETWEEN ? AND ?"]
        params: list[Any] = [scope.start, scope.end]
        if scope.city is not None:
            clauses.append("s.city=?")
            params.append(scope.city)
        if scope.stores:
            clauses.append(
                "c.store_id IN (" + ",".join("?" for _ in scope.stores) + ")"
            )
            params.extend("S03" if s == "S07" else s for s in scope.stores)
        if scope.keywords:
            clauses.append(
                "c.keyword IN (" + ",".join("?" for _ in scope.keywords) + ")"
            )
            params.extend(scope.keywords)
        return " AND ".join(clauses), params

    def evidence(self, scope: Scope) -> list[Row]:
        where, filters = self._where(scope)
        position = " AND p.position<=8" if scope.depth == "first_screen" else ""
        cells_sql = f"""SELECT c.*,s.city,s.name,k.monthly_searches,
          COALESCE(SUM(CASE WHEN p.sponsored=0 THEN 1 ELSE 0 END),0) organic_slots,
          COALESCE(SUM(CASE WHEN p.sponsored=1 THEN 1 ELSE 0 END),0) sponsored_slots,
          COALESCE(SUM(CASE WHEN p.sponsored=0 AND p.brand=?
            THEN 1 ELSE 0 END),0) organic_target,
          COALESCE(SUM(CASE WHEN p.sponsored=1 AND p.brand=?
            THEN 1 ELSE 0 END),0) sponsored_target
          FROM cells c JOIN stores s ON s.store_id=c.store_id
          JOIN keywords k ON k.keyword=c.keyword
          LEFT JOIN placements p ON p.cell_id=c.id{position}
          WHERE {where} GROUP BY c.id ORDER BY c.day,c.store_id,c.keyword"""
        observations_sql = f"""SELECT c.id cell_id,c.store_id,c.keyword,c.day,c.status,
          c.first_screen,c.full_search,k.monthly_searches,p.*,pg.attempt_id
          FROM cells c JOIN stores s ON s.store_id=c.store_id
          JOIN keywords k ON k.keyword=c.keyword
          JOIN placements p ON p.cell_id=c.id
          JOIN pages pg ON pg.cell_id=p.cell_id AND pg.page=p.page
          WHERE {where} ORDER BY c.day,c.store_id,c.keyword,p.position"""
        products_sql = (
            "SELECT DISTINCT product_id,title FROM placements WHERE brand=? "
            "ORDER BY product_id,title"
        )
        queries = [
            ("cells", cells_sql, ["Peakfuel", "Peakfuel", *filters]),
            ("observations", observations_sql, filters),
            ("known_products", products_sql, ["Peakfuel"]),
        ]
        return [
            {
                "id": name,
                "sql": sql,
                "params": params,
                "rows": [dict(r) for r in self.conn.execute(sql, params)],
            }
            for name, sql, params in queries
        ]

    def dashboard(self, scope: Scope) -> Row:
        sources = self.evidence(scope)
        cells, observations, products = [q["rows"] for q in sources]
        evidence = {k: v for k, v in sources[0].items() if k != "rows"}
        observation_evidence = {k: v for k, v in sources[1].items() if k != "rows"}
        values = visibility(cells, scope.depth, evidence)
        by_day: dict[str, list[Row]] = {}
        days = (
            date.fromisoformat(scope.end) - date.fromisoformat(scope.start)
        ).days + 1
        for offset in range(days):
            by_day[
                (date.fromisoformat(scope.start) + timedelta(days=offset)).isoformat()
            ] = []
        for cell in cells:
            by_day[cell["day"]].append(cell)
        trend = [
            {
                "day": day,
                "visibility": visibility(rows, scope.depth, evidence),
                "coverage": coverage(rows),
            }
            for day, rows in by_day.items()
        ]
        before = {
            (r["store_id"], r["keyword"]): r
            for r in by_day[scope.start]
            if r[scope.depth]
        }
        after = {
            (r["store_id"], r["keyword"]): r
            for r in by_day[scope.end]
            if r[scope.depth]
        }
        matched = (
            sorted(before.keys() & after.keys()) if scope.start != scope.end else []
        )
        previous = visibility([before[k] for k in matched], scope.depth, evidence)
        current = visibility([after[k] for k in matched], scope.depth, evidence)
        comparison: Row = {
            "start": scope.start,
            "end": scope.end,
            "matched_cells": len(matched),
            "previous": previous,
            "current": current,
        }
        losses = []
        for channel in ("organic", "sponsored"):
            comparison[channel] = {}
            for metric in ("slot_share", "presence"):
                a, b = (
                    previous[channel][metric]["value"],
                    current[channel][metric]["value"],
                )
                comparison[channel][metric + "_delta"] = (
                    b - a if a is not None and b is not None else None
                )
            for key in matched:
                a, b = before[key], after[key]
                old = ratio(a[channel + "_target"], a[channel + "_slots"])
                new = ratio(b[channel + "_target"], b[channel + "_slots"])
                previous_count = a[channel + "_target"]
                current_count = b[channel + "_target"]
                previous_presence = int(previous_count > 0)
                current_presence = int(current_count > 0)
                share_loss = (
                    old["value"] is not None
                    and new["value"] is not None
                    and new["value"] < old["value"]
                )
                if share_loss or current_count < previous_count:
                    losses.append(
                        {
                            "store_id": key[0],
                            "keyword": key[1],
                            "channel": channel,
                            "previous": old,
                            "current": new,
                            "previous_count": previous_count,
                            "current_count": current_count,
                            "count_delta": current_count - previous_count,
                            "previous_presence": previous_presence,
                            "current_presence": current_presence,
                            "presence_delta": current_presence - previous_presence,
                            "weighted_slot_loss": (previous_count - current_count)
                            * a["monthly_searches"],
                            "evidence": evidence,
                        }
                    )
        losses.sort(
            key=lambda r: (-r["weighted_slot_loss"], r["store_id"], r["keyword"])
        )
        return {
            "scope": asdict(scope),
            "coverage": coverage(cells),
            "visibility": values,
            "daily_trend": trend,
            "comparison": comparison,
            "losses": losses,
            "stock": self._stock(cells, observations, products),
            "competitor_movement": self._competitors(
                scope, observations, matched, observation_evidence
            ),
            "evidence": sources,
        }

    def _stock(
        self, cells: list[Row], observations: list[Row], products: list[Row]
    ) -> list[Row]:
        known = {p["product_id"]: p["title"] for p in products}
        groups: dict[tuple[str, str, str], list[Row]] = {}
        store_days = sorted({(c["store_id"], c["day"]) for c in cells})
        for obs in observations:
            if obs["brand"] == "Peakfuel":
                groups.setdefault(
                    (obs["store_id"], obs["day"], obs["product_id"]), []
                ).append(obs)
        result = []
        for store, day in store_days:
            for product, title in known.items():
                rows = groups.get((store, day, product), [])
                states = {bool(r["in_stock"]) for r in rows}
                state = (
                    "conflict"
                    if len(states) > 1
                    else "in_stock"
                    if states == {True}
                    else "out_of_stock"
                    if states == {False}
                    else "unknown"
                )
                result.append(
                    {
                        "store_id": store,
                        "day": day,
                        "product_id": product,
                        "title": title,
                        "state": state,
                        "observations": rows,
                    }
                )
        return result

    def _competitors(
        self,
        scope: Scope,
        observations: list[Row],
        matched: list[tuple[str, str]],
        evidence: Row,
    ) -> list[Row]:
        cohort = set(matched)
        counts: dict[tuple[str, str], list[float]] = {}
        positions: dict[tuple[str, str, str, int], Row] = {}
        for row in observations:
            if (row["store_id"], row["keyword"]) not in cohort or (
                scope.depth == "first_screen" and row["position"] > 8
            ):
                continue
            if row["day"] not in (scope.start, scope.end):
                continue
            channel = "sponsored" if row["sponsored"] else "organic"
            positions[
                (row["day"], row["store_id"], row["keyword"], row["position"])
            ] = row
            values = counts.setdefault((row["brand"], channel), [0, 0])
            values[int(row["day"] == scope.end)] += row["monthly_searches"]
        denominators = {
            c: [sum(v[i] for (b, ch), v in counts.items() if ch == c) for i in (0, 1)]
            for c in ("organic", "sponsored")
        }
        result = []
        coordinates = sorted({(s, k, p) for _, s, k, p in positions})
        for (brand, channel), (old, new) in counts.items():
            if brand == "Peakfuel":
                continue
            a, b = (
                ratio(old, denominators[channel][0]),
                ratio(new, denominators[channel][1]),
            )
            changes = []
            for store, keyword, position in coordinates:
                prior = positions.get((scope.start, store, keyword, position))
                later = positions.get((scope.end, store, keyword, position))
                old_identity = (
                    (prior["brand"], bool(prior["sponsored"])) if prior else None
                )
                new_identity = (
                    (later["brand"], bool(later["sponsored"])) if later else None
                )
                owner = (brand, channel == "sponsored")
                if old_identity != new_identity and owner in (
                    old_identity,
                    new_identity,
                ):
                    changes.append(
                        {
                            "store_id": store,
                            "keyword": keyword,
                            "position": position,
                            "from_day": scope.start,
                            "to_day": scope.end,
                            "previous_brand": prior["brand"] if prior else None,
                            "current_brand": later["brand"] if later else None,
                            "previous_attempt_id": prior["attempt_id"]
                            if prior
                            else None,
                            "current_attempt_id": later["attempt_id"]
                            if later
                            else None,
                        }
                    )
            result.append(
                {
                    "brand": brand,
                    "channel": channel,
                    "previous": a,
                    "current": b,
                    "weighted_slot_gain": new - old,
                    "slot_changes": changes,
                    "slot_share_delta": b["value"] - a["value"]
                    if a["value"] is not None and b["value"] is not None
                    else None,
                    "evidence": evidence,
                }
            )
        return sorted(result, key=lambda r: (-r["weighted_slot_gain"], r["brand"]))
