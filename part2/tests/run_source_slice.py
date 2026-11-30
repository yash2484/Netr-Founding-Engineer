"""Manual, small real-source check. Starts the unchanged mock, never a full crawl."""

import argparse
import asyncio
import json
import socket
import subprocess
import sys
from pathlib import Path

import httpx

from peakfuel import db
from peakfuel.analytics import Analytics, Scope
from peakfuel.crawl import Crawler, Pacer
from peakfuel.quality import Keywords, Stores


async def run(path: Path, port: int) -> None:
    base_url = f"http://127.0.0.1:{port}"
    conn = db.connect(path)
    pacer = Pacer(10)
    try:
        async with httpx.AsyncClient() as client:
            for _ in range(100):
                try:
                    response = await client.get(base_url + "/health")
                    response.raise_for_status()
                    break
                except httpx.RequestError:
                    await asyncio.sleep(0.05)
            else:
                raise RuntimeError("mock did not start")
            catalogs = {}
            for endpoint in ("stores", "keywords"):
                await pacer.wait()
                attempt = db.begin_attempt(conn, None, None, "/v1/" + endpoint)
                response = await client.get(base_url + "/v1/" + endpoint)
                response.raise_for_status()
                db.finish_attempt(conn, attempt, 200, response.content, None)
                catalogs[endpoint] = response.json()
            stores = Stores.model_validate(catalogs["stores"])
            keywords = Keywords.model_validate(catalogs["keywords"])
            db.initialize(
                conn,
                [
                    s.model_dump()
                    for s in stores.stores
                    if s.store_id in ("S01", "S04", "S10")
                ],
                [
                    k.model_dump()
                    for k in keywords.keywords
                    if k.keyword in ("protein bar", "matcha powder")
                ],
                "2026-11-11",
                "2026-11-11",
                base_url,
            )
            await Crawler(conn, base_url, client=client, pacer=pacer).run()
        result = Analytics(conn).dashboard(Scope("2026-11-11", "2026-11-11"))
        print(
            json.dumps(
                {
                    "db": str(path),
                    "status": db.status(conn),
                    "raw_bytes": conn.execute(
                        "SELECT sum(length(body)) FROM attempts"
                    ).fetchone()[0],
                    "first_screen_cells": result["coverage"]["first_screen_cells"],
                    "sponsored_slots": [
                        dict(r)
                        for r in conn.execute("""SELECT c.store_id,c.keyword,
                p.position,p.brand FROM placements p JOIN cells c ON c.id=p.cell_id
                WHERE c.keyword='protein bar' AND p.sponsored=1
                ORDER BY c.store_id,p.position""")
                    ],
                    "stock_states": {
                        state: sum(r["state"] == state for r in result["stock"])
                        for state in ("in_stock", "out_of_stock", "conflict", "unknown")
                    },
                },
                indent=2,
            )
        )
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    args = parser.parse_args()
    if args.db.exists():
        parser.error("use a fresh DB for this source slice")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    mock = Path(__file__).resolve().parents[2] / "relevant-docs" / "quickshelf_mock.py"
    process = subprocess.Popen(
        [sys.executable, str(mock), "--port", str(port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        asyncio.run(run(args.db, port))
    finally:
        process.terminate()
        process.wait(timeout=10)


if __name__ == "__main__":
    main()
