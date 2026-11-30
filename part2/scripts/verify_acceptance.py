"""Read-only acceptance checks for the completed Peakfuel SQLite crawl."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import httpx

PART2 = Path(__file__).resolve().parents[1]
DEFAULT_DB = PART2 / "data" / "peakfuel.sqlite3"


class CheckFailure(Exception):
    pass


def check(name: str, condition: bool, detail: str) -> None:
    if not condition:
        raise CheckFailure(f"{name}: {detail}")
    print(f"PASS {name}: {detail}")


def rows(
    conn: sqlite3.Connection, sql: str, params: tuple[object, ...] = ()
) -> list[sqlite3.Row]:
    return conn.execute(sql, params).fetchall()


def verify(conn: sqlite3.Connection) -> None:
    total = conn.execute("SELECT count(*) FROM cells").fetchone()[0]
    statuses = dict(rows(conn, "SELECT status,count(*) FROM cells GROUP BY status"))
    check(
        "cell-accounting",
        total == 1848 and sum(statuses.values()) == total,
        f"{total} cells; statuses={statuses}",
    )
    check(
        "status-vocabulary",
        set(statuses)
        <= {"complete", "partial", "missing", "soft_fail_resolved", "genuine_empty"},
        str(statuses),
    )
    check(
        "final-cell-statuses",
        not rows(
            conn, "SELECT id,status FROM cells WHERE status IS NULL OR trim(status)=''"
        ),
        "every cell has a status",
    )

    pages = dict(rows(conn, "SELECT state,count(*) FROM pages GROUP BY state"))
    check("no-pending-pages", not (set(pages) & {"pending", "running"}), str(pages))
    check(
        "placement-uniqueness",
        not rows(
            conn,
            "SELECT cell_id,position,count(*) n FROM placements "
            "GROUP BY cell_id,position HAVING n>1",
        ),
        "unique cell/position keys",
    )
    check(
        "alias-excluded",
        conn.execute("SELECT count(*) FROM cells WHERE store_id='S07'").fetchone()[0]
        == 0
        and conn.execute(
            "SELECT count(*) FROM placements p JOIN cells c ON c.id=p.cell_id "
            "WHERE c.store_id='S07'"
        ).fetchone()[0]
        == 0,
        "S07 has no cells or placements",
    )
    check(
        "coverage-reasons",
        not rows(
            conn,
            "SELECT id,status FROM cells "
            "WHERE status IN ('partial','missing') "
            "AND (reason IS NULL OR trim(reason)='')",
        ),
        "partial/missing cells have reasons",
    )

    nov9 = conn.execute(
        "SELECT count(*) FROM cells WHERE day='2026-11-09' AND status='partial'"
    ).fetchone()[0]
    matcha_outage = conn.execute(
        "SELECT count(*) FROM cells WHERE day='2026-11-09' "
        "AND store_id IN ('S01','S02','S04','S05','S06') "
        "AND status='partial'"
    ).fetchone()[0]
    matcha_page_one = conn.execute(
        "SELECT count(*) FROM cells WHERE day='2026-11-09' "
        "AND store_id IN ('S01','S02','S04','S05','S06') "
        "AND keyword='matcha powder' AND status='complete'"
    ).fetchone()[0]
    check(
        "nov9-outage",
        nov9 == 55 and matcha_outage == 55 and matcha_page_one == 5,
        f"partial={nov9}, affected_partial={matcha_outage}, "
        f"matcha_page1_complete={matcha_page_one}",
    )

    pune_matcha = conn.execute(
        "SELECT count(*) FROM cells c JOIN stores s ON s.store_id=c.store_id "
        "WHERE s.city='Pune' AND c.keyword='matcha powder' "
        "AND c.status='genuine_empty'"
    ).fetchone()[0]
    check("pune-matcha-empty", pune_matcha == 70, f"{pune_matcha} genuine_empty cells")

    brawn = conn.execute("""SELECT count(*) FROM placements p
        JOIN cells c ON c.id=p.cell_id JOIN stores s ON s.store_id=c.store_id
        WHERE p.brand='Brawn' AND p.sponsored=1 AND p.position IN (1,5)
          AND c.day>='2026-11-11'
          AND s.city='Bengaluru'
          AND c.keyword IN ('protein bar','energy bar')""").fetchone()[0]
    brawn_invalid = conn.execute("""SELECT count(*) FROM placements p
        JOIN cells c ON c.id=p.cell_id JOIN stores s ON s.store_id=c.store_id
        WHERE p.brand='Brawn' AND p.sponsored=1 AND c.day>='2026-11-11'
          AND s.city='Bengaluru'
          AND c.keyword IN ('protein bar','energy bar')
          AND (p.position NOT IN (1,5) OR p.sponsored != 1)""").fetchone()[0]
    check(
        "brawn-sponsored-push",
        brawn > 0 and brawn_invalid == 0,
        f"{brawn} observed Brawn position-1/5 sponsored rows; invalid={brawn_invalid}",
    )

    oos = conn.execute(
        """SELECT count(*) FROM placements p JOIN cells c ON c.id=p.cell_id
        WHERE p.product_id='P001' AND c.store_id IN ('S04','S05')
          AND c.day>='2026-11-11' AND p.in_stock=0"""
    ).fetchone()[0]
    all_oos = conn.execute(
        "SELECT count(*) FROM placements WHERE product_id='P001' AND in_stock=0"
    ).fetchone()[0]
    check(
        "hero-stockout",
        oos == 16,
        f"{oos} observed target P001 out-of-stock rows; total P001 OOS={all_oos}",
    )
    print(f"INFO observed-status-counts: {statuses}")
    print(
        f"INFO observed-pattern-counts: brawn={brawn}, "
        f"p001_target_oos={oos}, p001_total_oos={all_oos}"
    )


def fixed_intent(kind: str) -> dict[str, object]:
    return {
        "intent": kind,
        "period": "selected",
        "start": None,
        "end": None,
        "city_mode": "inherit",
        "stores_mode": "inherit",
        "keywords_mode": "inherit",
        "city": None,
        "stores": [],
        "keywords": [],
        "depth": None,
        "channel": "both",
        "grouping": "overall",
        "metric": "presence" if kind == "presence" else "slot_share",
        "clarification": None,
    }


class FixedProvider:
    def __init__(self, kind: str) -> None:
        self.payload = fixed_intent(kind)

    async def interpret(
        self, question: str, context: dict[str, object]
    ) -> dict[str, object]:
        return self.payload


async def verify_ask(db: Path) -> None:
    sys.path.insert(0, str(PART2 / "src"))
    from peakfuel.api import create_app

    scope_filters = {
        "city": "Bengaluru",
        "keywords": ["protein bar"],
        "start": "2026-11-08",
        "end": "2026-11-14",
        "depth": "first_screen",
    }
    checks = [
        ("visibility", "visibility protein thisweek"),
        ("losses", "losses protein thisweek"),
        ("stock", "stock protein thisweek"),
        ("competitors", "competitors protein thisweek"),
    ]
    coverage_filters = {
        "city": "Bengaluru",
        "start": "2026-11-09",
        "end": "2026-11-09",
        "depth": "first_screen",
    }
    checks.append(("coverage", "coverage Nov 9"))
    for kind, question in checks:
        filters = coverage_filters if kind == "coverage" else scope_filters
        app = create_app(db, provider=FixedProvider(kind))
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://acceptance"
        ) as scoped:
            answer_response = await scoped.post(
                "/api/ask", json={"question": question, "filters": filters}
            )
            check(
                f"ask-{kind}-http",
                answer_response.status_code == 200,
                str(answer_response.status_code),
            )
            answer = answer_response.json()
            check(
                f"ask-{kind}-answered",
                answer["status"] == "answered" and len(answer["results"]) == 1,
                answer.get("answer", ""),
            )
            dashboard = (
                await scoped.get(
                    "/api/dashboard",
                    params=[
                        (key, value)
                        for key, values in filters.items()
                        for value in (values if isinstance(values, list) else [values])
                    ],
                )
            ).json()
            result = answer["results"][0]
            check(
                f"ask-{kind}-scope",
                result["scope"] == dashboard["scope"]
                and result["coverage"] == dashboard["coverage"],
                str(result["scope"]),
            )
            if kind == "visibility":
                check(
                    "ask-visibility-numbers",
                    result["visibility"] == dashboard["visibility"],
                    "visibility matches dashboard analytics",
                )
            elif kind == "losses":
                check(
                    "ask-losses-numbers",
                    result["losses"] == dashboard["losses"][:100],
                    f"{len(dashboard['losses'])} analytics losses",
                )
            elif kind == "stock":
                check(
                    "ask-stock-numbers",
                    result["stock"] == dashboard["stock"][:100],
                    f"{len(dashboard['stock'])} analytics stock states",
                )
            elif kind == "competitors":
                check(
                    "ask-competitor-numbers",
                    result["competitor_movement"]
                    == dashboard["competitor_movement"][:100],
                    f"{len(dashboard['competitor_movement'])} analytics "
                    "competitor rows",
                )
            else:
                check(
                    "ask-coverage-health",
                    result["coverage"] == dashboard["coverage"],
                    str(result["coverage"]),
                )
            for evidence in answer["evidence"]:
                with sqlite3.connect(
                    f"file:{db.resolve().as_posix()}?mode=ro", uri=True
                ) as evidence_db:
                    evidence_db.row_factory = sqlite3.Row
                    evidence_rows = [
                        dict(row)
                        for row in evidence_db.execute(
                            evidence["sql"], evidence["params"]
                        )
                    ]
                check(
                    f"ask-{kind}-evidence-{evidence['id']}",
                    evidence_rows == evidence["rows"],
                    f"{len(evidence_rows)} exact rows",
                )
            print(
                f"PASS ask-fixture: {question} uses injected QuestionIntent; "
                "no live LLM"
            )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument(
        "--checkpoint-attempt",
        type=int,
        help="Validate accepted-page links at or below this attempt ID.",
    )
    parser.add_argument(
        "--checkpoint-count",
        type=int,
        help="Expected accepted-page link count for the checkpoint subset.",
    )
    parser.add_argument(
        "--checkpoint-digest",
        help="SHA-256 of sorted JSON accepted (cell_id, page, attempt_id) tuples.",
    )
    args = parser.parse_args()
    try:
        uri = f"file:{args.db.resolve().as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        verify(conn)
        asyncio.run(verify_ask(args.db))
        accepted = conn.execute(
            "SELECT count(*) FROM pages WHERE state='accepted'"
        ).fetchone()[0]
        attempts = conn.execute("SELECT count(*) FROM attempts").fetchone()[0]
        checkpoint_count = checkpoint_digest = None
        if args.checkpoint_attempt is not None:
            checkpoint_rows = conn.execute(
                """SELECT cell_id,page,attempt_id FROM pages
                   WHERE state='accepted' AND attempt_id<=?
                   ORDER BY cell_id,page,attempt_id""",
                (args.checkpoint_attempt,),
            ).fetchall()
            checkpoint_tuples = [tuple(row) for row in checkpoint_rows]
            checkpoint_count = len(checkpoint_tuples)
            checkpoint_digest = hashlib.sha256(
                json.dumps(checkpoint_tuples).encode()
            ).hexdigest()
            if args.checkpoint_count is not None:
                check(
                    "checkpoint-count",
                    checkpoint_count == args.checkpoint_count,
                    f"observed={checkpoint_count} expected={args.checkpoint_count}",
                )
            if args.checkpoint_digest is not None:
                check(
                    "checkpoint-digest",
                    checkpoint_digest == args.checkpoint_digest,
                    checkpoint_digest,
                )
        elif args.checkpoint_count is not None or args.checkpoint_digest is not None:
            raise CheckFailure(
                "checkpoint-count and checkpoint-digest require --checkpoint-attempt"
            )
        print(
            f"SUMMARY PASS db={args.db} accepted_pages={accepted} "
            f"attempts={attempts} checkpoint_count={checkpoint_count} "
            f"checkpoint_digest={checkpoint_digest}"
        )
        conn.close()
        return 0
    except (OSError, sqlite3.Error, CheckFailure) as exc:
        print(f"SUMMARY FAIL {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
