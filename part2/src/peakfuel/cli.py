"""Run with `peakfuel crawl ...` or `peakfuel status --db ...`."""

import argparse
import asyncio
import json
import logging
from datetime import date

from peakfuel import db
from peakfuel.crawl import Crawler


def main() -> None:
    parser = argparse.ArgumentParser(prog="peakfuel")
    commands = parser.add_subparsers(dest="command", required=True)
    crawl = commands.add_parser("crawl")
    crawl.add_argument("--db", required=True)
    crawl.add_argument("--base-url", default="http://127.0.0.1:8765")
    crawl.add_argument("--start", required=True, type=date.fromisoformat)
    crawl.add_argument("--end", required=True, type=date.fromisoformat)
    crawl.add_argument("--rate", type=float, default=10)
    crawl.add_argument("--concurrency", type=int, default=4)
    status = commands.add_parser("status")
    status.add_argument("--db", required=True)
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    if args.command == "crawl" and args.start > args.end:
        parser.error("--start must precede --end")
    conn = db.connect(args.db)
    try:
        if args.command == "crawl":
            try:
                asyncio.run(
                    Crawler(
                        conn,
                        args.base_url,
                        rate=args.rate,
                        concurrency=args.concurrency,
                    ).run(args.start.isoformat(), args.end.isoformat())
                )
            except KeyboardInterrupt:
                db.resume(conn)
                print(json.dumps(db.status(conn), indent=2))
                raise SystemExit(130) from None
        print(json.dumps(db.status(conn), indent=2))
    finally:
        conn.close()
