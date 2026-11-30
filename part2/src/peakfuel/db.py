"""Small single-writer SQLite ledger; raw attempts survive normalization failures."""

import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from peakfuel.quality import Keyword, Page, Store

SCHEMA = """
CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stores(
 store_id TEXT PRIMARY KEY, canonical_id TEXT NOT NULL, name TEXT NOT NULL,
 city TEXT NOT NULL, lat REAL NOT NULL, lng REAL NOT NULL);
CREATE TABLE IF NOT EXISTS keywords(
 keyword TEXT PRIMARY KEY, monthly_searches INTEGER NOT NULL CHECK(monthly_searches>0));
CREATE TABLE IF NOT EXISTS cells(
 id INTEGER PRIMARY KEY, store_id TEXT NOT NULL REFERENCES stores,
 keyword TEXT NOT NULL REFERENCES keywords, day TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'missing', first_screen INTEGER NOT NULL DEFAULT 0,
 full_search INTEGER NOT NULL DEFAULT 0, reason TEXT,
 UNIQUE(store_id,keyword,day));
CREATE INDEX IF NOT EXISTS cells_scope ON cells(day,store_id,keyword);
CREATE TABLE IF NOT EXISTS pages(
 cell_id INTEGER NOT NULL REFERENCES cells,
 page INTEGER NOT NULL CHECK(page BETWEEN 1 AND 3),
 state TEXT NOT NULL DEFAULT 'pending', total INTEGER,
 attempt_id INTEGER REFERENCES attempts,
 reason TEXT, PRIMARY KEY(cell_id,page));
CREATE TABLE IF NOT EXISTS attempts(
 id INTEGER PRIMARY KEY, cell_id INTEGER REFERENCES cells, page INTEGER,
 endpoint TEXT NOT NULL,
 started_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
 finished_at TEXT, status_code INTEGER, body BLOB,
 outcome TEXT NOT NULL DEFAULT 'running',
 error TEXT, retry_after REAL);
CREATE INDEX IF NOT EXISTS attempts_page ON attempts(cell_id,page);
CREATE TABLE IF NOT EXISTS placements(
 cell_id INTEGER NOT NULL, page INTEGER NOT NULL, position INTEGER NOT NULL,
 product_id TEXT NOT NULL, title TEXT NOT NULL, brand TEXT NOT NULL,
 price REAL NOT NULL, mrp REAL NOT NULL, in_stock INTEGER NOT NULL,
 sponsored INTEGER NOT NULL, PRIMARY KEY(cell_id,position),
 FOREIGN KEY(cell_id,page) REFERENCES pages(cell_id,page));
CREATE INDEX IF NOT EXISTS placements_product ON placements(product_id,cell_id);
"""


def connect(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    return conn


def initialize(
    conn: sqlite3.Connection,
    stores: list[dict[str, Any]],
    keywords: list[dict[str, Any]],
    start: str,
    end: str,
    base_url: str,
) -> None:
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if first > last:
        raise ValueError("start must precede end")
    parsed_stores = [Store.model_validate(s) for s in stores]
    parsed_keywords = [Keyword.model_validate(k) for k in keywords]
    if not parsed_stores or not parsed_keywords:
        raise ValueError("empty catalog")
    if len({s.store_id for s in parsed_stores}) != len(stores):
        raise ValueError("duplicate store")
    if len({k.keyword for k in parsed_keywords}) != len(keywords):
        raise ValueError("duplicate keyword")
    ids = {s.store_id for s in parsed_stores}
    if "S07" in ids and "S03" not in ids:
        raise ValueError("alias target absent")
    config = {"start": start, "end": end, "base_url": base_url.rstrip("/")}
    existing = dict(conn.execute("SELECT key,value FROM metadata"))
    if "start" in existing and any(existing.get(k) != v for k, v in config.items()):
        raise ValueError("database scope/source differs; use a new database")
    with conn:
        if "start" in existing:
            return
        conn.executemany("INSERT OR IGNORE INTO metadata VALUES (?,?)", config.items())
        conn.executemany(
            "INSERT INTO stores VALUES (?,?,?,?,?,?)",
            [
                (
                    s.store_id,
                    "S03" if s.store_id == "S07" else s.store_id,
                    s.name,
                    s.city,
                    s.lat,
                    s.lng,
                )
                for s in parsed_stores
            ],
        )
        conn.executemany(
            "INSERT INTO keywords VALUES (?,?)",
            [(k.keyword, k.monthly_searches) for k in parsed_keywords],
        )
        conn.executemany(
            "INSERT INTO cells(store_id,keyword,day) VALUES (?,?,?)",
            [
                (s.store_id, k.keyword, (first + timedelta(days=d)).isoformat())
                for s in parsed_stores
                if s.store_id != "S07"
                for k in parsed_keywords
                for d in range((last - first).days + 1)
            ],
        )
        conn.execute("INSERT INTO pages(cell_id,page) SELECT id,1 FROM cells")


def begin_attempt(
    conn: sqlite3.Connection, cell: int | None, page: int | None, endpoint: str
) -> int:
    with conn:
        cursor = conn.execute(
            "INSERT INTO attempts(cell_id,page,endpoint) VALUES (?,?,?)",
            (cell, page, endpoint),
        )
        if cell is not None:
            conn.execute(
                "UPDATE pages SET state='running' WHERE cell_id=? AND page=?",
                (cell, page),
            )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def finish_attempt(
    conn: sqlite3.Connection,
    attempt: int,
    status_code: int | None,
    body: bytes | None,
    error: str | None,
    retry_after: float | None = None,
) -> None:
    with conn:
        conn.execute(
            """UPDATE attempts SET finished_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'),
          status_code=?,body=?,error=?,outcome=?,retry_after=? WHERE id=?""",
            (
                status_code,
                body,
                error,
                "rejected" if error else "received",
                retry_after,
                attempt,
            ),
        )


def page_budget(conn: sqlite3.Connection, cell: int, page: int) -> int:
    return int(
        conn.execute(
            "SELECT count(*) FROM attempts WHERE cell_id=? AND page=?", (cell, page)
        ).fetchone()[0]
    )


def refresh_cell(conn: sqlite3.Connection, cell: int) -> None:
    pages = conn.execute(
        "SELECT * FROM pages WHERE cell_id=? ORDER BY page", (cell,)
    ).fetchall()
    first = bool(pages and pages[0]["state"] == "accepted")
    full = first and all(p["state"] == "accepted" for p in pages)
    reason = next((p["reason"] for p in pages if p["reason"]), None)
    resolved = conn.execute(
        "SELECT 1 FROM attempts WHERE cell_id=? AND error='soft_empty' LIMIT 1", (cell,)
    ).fetchone()
    state = (
        (
            "genuine_empty"
            if pages[0]["total"] == 0
            else "soft_fail_resolved"
            if resolved
            else "complete"
        )
        if full
        else "partial"
        if first
        else "missing"
    )
    conn.execute(
        "UPDATE cells SET status=?,first_screen=?,full_search=?,reason=? WHERE id=?",
        (state, int(first), int(full), reason, cell),
    )


def accept(conn: sqlite3.Connection, cell: int, page: Page, attempt: int) -> None:
    with conn:
        current = conn.execute(
            "SELECT state FROM pages WHERE cell_id=? AND page=?", (cell, page.page)
        ).fetchone()
        if current is not None and current[0] == "accepted":
            raise sqlite3.IntegrityError("page already accepted")
        prior = conn.execute(
            "SELECT total FROM pages WHERE cell_id=? AND state='accepted' LIMIT 1",
            (cell,),
        ).fetchone()
        if prior is not None and prior[0] != page.total:
            raise ValueError("cross-page total mismatch")
        source = conn.execute(
            "SELECT * FROM attempts WHERE id=?", (attempt,)
        ).fetchone()
        identity = conn.execute("SELECT * FROM cells WHERE id=?", (cell,)).fetchone()
        if (
            source is None
            or identity is None
            or (
                source["cell_id"],
                source["page"],
                source["status_code"],
                source["outcome"],
            )
            != (cell, page.page, 200, "received")
        ):
            raise ValueError("accepted page requires a successful linked attempt")
        if (page.store_id, page.keyword, page.day) != (
            identity["store_id"],
            identity["keyword"],
            identity["day"],
        ):
            raise ValueError("cell identity mismatch")
        conn.execute(
            """UPDATE pages SET state='accepted',total=?,attempt_id=?,reason=NULL
               WHERE cell_id=? AND page=?""",
            (page.total, attempt, cell, page.page),
        )
        conn.executemany(
            "INSERT INTO placements VALUES (?,?,?,?,?,?,?,?,?,?)",
            [
                (
                    cell,
                    page.page,
                    r.position,
                    r.product_id,
                    r.title,
                    r.brand,
                    r.price,
                    r.mrp,
                    int(r.in_stock),
                    int(r.sponsored),
                )
                for r in page.results
            ],
        )
        if page.has_next:
            conn.execute(
                "INSERT OR IGNORE INTO pages(cell_id,page) VALUES (?,?)",
                (cell, page.page + 1),
            )
        conn.execute("UPDATE attempts SET outcome='accepted' WHERE id=?", (attempt,))
        refresh_cell(conn, cell)


def fail_page(conn: sqlite3.Connection, cell: int, page: int, reason: str) -> None:
    with conn:
        conn.execute(
            "UPDATE pages SET state='exhausted',reason=? WHERE cell_id=? AND page=?",
            (reason, cell, page),
        )
        refresh_cell(conn, cell)


def resume(conn: sqlite3.Connection) -> None:
    with conn:
        conn.execute(
            """UPDATE attempts SET outcome='interrupted',error='interrupted',
               finished_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
               WHERE outcome='running'"""
        )
        conn.execute("UPDATE pages SET state='pending' WHERE state='running'")
        for row in conn.execute("SELECT id FROM cells").fetchall():
            refresh_cell(conn, row[0])


def status(conn: sqlite3.Connection) -> dict[str, Any]:
    return {
        "coverage": dict(
            conn.execute("SELECT status,count(*) FROM cells GROUP BY status")
        ),
        "pages": dict(conn.execute("SELECT state,count(*) FROM pages GROUP BY state")),
        "attempts": conn.execute("SELECT count(*) FROM attempts").fetchone()[0],
        "placements": conn.execute("SELECT count(*) FROM placements").fetchone()[0],
    }
