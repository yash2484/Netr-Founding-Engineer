"""Read-only scope validation and bounded evidence delivery over Analytics."""

import logging
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from types import TracebackType
from typing import Any

from peakfuel.analytics import Analytics, Scope
from peakfuel.api_models import (
    Catalogs,
    Dashboard,
    Filters,
    QueryId,
    QueryPage,
    ScopeInfo,
)

logger = logging.getLogger(__name__)

FORMULAS = {
    "slot_share": "sum(monthly_searches * Peakfuel channel slots) / "
    "sum(monthly_searches * observed channel slots), over eligible cells; "
    "zero denominator = null. Channels remain separate.",
    "presence": "sum(monthly_searches for eligible cells with Peakfuel in channel) / "
    "sum(monthly_searches for eligible cells); zero denominator = null.",
    "coverage": "Eligible search-volume weight / expected search-volume weight. "
    "Missing cells never contribute zero to measured metrics.",
    "comparison": "End minus start on matched eligible store/keyword cohorts only; "
    "one-day scopes have no comparison cohort. Changes do not establish causality.",
    "depth": "first_screen uses positions 1-8 and accepted page 1; "
    "full_search requires complete pagination. Partial cells can qualify first_screen.",
    "stock": "Accepted product observations across all positions of scoped searches: "
    "all true=in_stock, all false=out_of_stock, mixed=conflict, absent=unknown. "
    "Known products are discovered database-wide, not a complete platform catalog.",
}


class APIError(Exception):
    def __init__(self, code: str, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


class Reader:
    def __init__(self, path: str | Path) -> None:
        self.path = path
        self._sources: dict[Scope, list[dict[str, Any]]] = {}

    def __enter__(self) -> "Reader":
        try:
            self.analytics = Analytics(self.path)
            self.conn = self.analytics.conn
            self.conn.execute("BEGIN")
            bounds = self.conn.execute("SELECT min(day),max(day) FROM cells").fetchone()
            if not bounds or bounds[0] is None:
                raise sqlite3.DatabaseError("no initialized cells")
            self.catalogs = Catalogs.model_validate(
                {
                    "dataset_start": bounds[0],
                    "dataset_end": bounds[1],
                    "stores": [
                        dict(r)
                        for r in self.conn.execute(
                            "SELECT store_id,canonical_id,name,city FROM stores "
                            "ORDER BY store_id"
                        )
                    ],
                    "keywords": [
                        dict(r)
                        for r in self.conn.execute(
                            "SELECT keyword,monthly_searches FROM keywords "
                            "ORDER BY keyword"
                        )
                    ],
                    "cities": [
                        r[0]
                        for r in self.conn.execute(
                            "SELECT DISTINCT city FROM stores ORDER BY city"
                        )
                    ],
                }
            )
            return self
        except sqlite3.Error:
            if hasattr(self, "analytics"):
                self.analytics.close()
            raise APIError(
                "dataset_unavailable",
                "Set PEAKFUEL_DB to an initialized Part 2 crawl database.",
                503,
            ) from None

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.analytics.close()

    def scope(self, filters: Filters) -> Scope:
        last = filters.end or self.catalogs.dataset_end
        first = filters.start or max(
            self.catalogs.dataset_start, last - timedelta(days=6)
        )
        if (
            first > last
            or first < self.catalogs.dataset_start
            or last > self.catalogs.dataset_end
        ):
            raise APIError(
                "invalid_dates", "Dates must be ordered and within dataset bounds."
            )
        if (last - first).days > 365:
            raise APIError("scope_too_large", "Select at most 366 dataset days.")
        city = filters.city
        if city is not None and city not in self.catalogs.cities:
            raise APIError("unknown_city", "Choose a city from the dashboard catalogs.")
        stores = {s.store_id: s for s in self.catalogs.stores}
        if any(s not in stores for s in filters.stores):
            raise APIError(
                "unknown_store", "Choose stores from the dashboard catalogs."
            )
        keywords = {k.keyword for k in self.catalogs.keywords}
        if any(k not in keywords for k in filters.keywords):
            raise APIError(
                "unknown_keyword", "Choose keywords from the dashboard catalogs."
            )
        if city and any(stores[s].city != city for s in filters.stores):
            raise APIError(
                "conflicting_filters",
                "Selected stores must belong to the selected city.",
            )
        return Scope(
            first.isoformat(),
            last.isoformat(),
            city,
            tuple(sorted({stores[s].canonical_id for s in filters.stores})),
            tuple(sorted(set(filters.keywords))),
            filters.depth,
        )

    def dashboard(self, scope: Scope) -> Dashboard:
        raw = self.analytics.dashboard(scope)
        raw["evidence"] = [
            {k: v for k, v in q.items() if k != "rows"} for q in raw["evidence"]
        ]
        self._sources[scope] = list(raw["evidence"])
        raw["catalogs"] = self.catalogs
        raw["formulas"] = FORMULAS
        raw["warnings"] = warnings(raw["coverage"], scope)
        return Dashboard.model_validate(raw)

    def queries(self, scope: Scope) -> list[dict[str, Any]]:
        # Analytics owns these templates. Only the attempt ledger projection is added.
        sources = self._sources.get(scope)
        if sources is None:
            sources = [
                {k: v for k, v in q.items() if k != "rows"}
                for q in self.analytics.evidence(scope)
            ]
        clauses = ["c.day BETWEEN ? AND ?"]
        params: list[str] = [scope.start, scope.end]
        if scope.city:
            clauses.append("s.city=?")
            params.append(scope.city)
        for column, values in (
            ("c.store_id", scope.stores),
            ("c.keyword", scope.keywords),
        ):
            if values:
                clauses.append(column + " IN (" + ",".join("?" for _ in values) + ")")
                params.extend(values)
        sql = (
            """SELECT a.id attempt_id,c.id cell_id,c.store_id,c.keyword,c.day,
          c.status,a.page,pg.state page_state,pg.attempt_id accepted_attempt_id,
          a.status_code,a.outcome,a.error,a.started_at,a.finished_at
          FROM attempts a JOIN cells c ON c.id=a.cell_id
          JOIN stores s ON s.store_id=c.store_id
          JOIN pages pg ON pg.cell_id=c.id AND pg.page=a.page
          WHERE """
            + " AND ".join(clauses)
            + " ORDER BY a.id"
        )
        if not any(q["id"] == "source_attempts" for q in sources):
            sources.append({"id": "source_attempts", "sql": sql, "params": params})
        self._sources[scope] = sources
        return sources

    def page(
        self,
        scope: Scope,
        query_id: QueryId,
        limit: int = 100,
        offset: int = 0,
    ) -> QueryPage:
        source = next(q for q in self.queries(scope) if q["id"] == query_id)
        sql, params = source["sql"], source["params"]
        total = self.conn.execute(
            "SELECT count(*) FROM (" + sql + ")", params
        ).fetchone()[0]
        paged_sql = "SELECT * FROM (" + sql + ") LIMIT ? OFFSET ?"
        paged_params = [*params, limit, offset]
        return QueryPage.model_validate(
            {
                "id": query_id,
                "sql": paged_sql,
                "params": paged_params,
                "rows": [dict(r) for r in self.conn.execute(paged_sql, paged_params)],
                "total_rows": total,
                "offset": offset,
                "limit": limit,
                "next_offset": offset + limit if offset + limit < total else None,
            }
        )


def scope_info(scope: Scope) -> ScopeInfo:
    return ScopeInfo(
        start=date.fromisoformat(scope.start),
        end=date.fromisoformat(scope.end),
        city=scope.city,
        stores=list(scope.stores),
        keywords=list(scope.keywords),
        depth=scope.depth,
    )


def warnings(coverage: dict[str, Any], scope: Scope) -> list[str]:
    result = []
    if coverage["states"].get("missing", 0):
        result.append("Missing searches are unmeasured, never zero.")
    if coverage["states"].get("partial", 0):
        result.append(
            "Partial searches retain first-screen evidence; excluded from full-search."
        )
    if not coverage[scope.depth + "_cells"]:
        result.append("No eligible searches in this scope; ratios may be null.")
    result.append(
        "Comparison uses matched endpoint cohorts; observed changes do not prove cause."
    )
    return result
