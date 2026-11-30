"""Command line: login, check, crawl, export."""

import argparse
import asyncio
import logging
import sys
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta, timezone

from .auth import open_session
from .client import HttpStatusLog, ServerRefusingError, Tools, ZeptoTools, auth_failure, find_error
from .config import DATA_DIR, KEYWORDS, LOCALITIES, OUTPUT_DIR, TOKEN_DIR, TOOL_SEARCH
from .crawler import SearchOutcome, crawl
from .export import export_run
from .runner import run_resiliently
from .storage import RawStore

# India has no daylight saving, and a fixed offset avoids needing tzdata on Windows.
IST = timezone(timedelta(hours=5, minutes=30), "IST")

EXPECTED_TOOLS = {
    "get_location_serviceability": {"latitude", "longitude"},
    "search_products": {"query", "pageNumber"},
    "get_product_details": {"product_variant_id"},
}

log = logging.getLogger("zepto_crawl")


def run_date_for(now_utc: datetime) -> str:
    """A crawl belongs to the India calendar day it starts on."""
    return now_utc.astimezone(IST).date().isoformat()


def configure_stdio() -> None:
    """Write UTF-8 to the console: replies contain ₹, which Windows' default cp1252 console rejects."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def _iso_date(value: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"expected YYYY-MM-DD, got {value!r}") from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m zepto_crawl", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("login", help="log in to Zepto's MCP server in the browser (phone + OTP)")
    sub.add_parser("check", help="confirm the tools this crawler needs exist with the expected parameters")
    crawl_cmd = sub.add_parser("crawl", help="crawl (or resume) every locality x keyword")
    crawl_cmd.add_argument("--date", type=_iso_date, help="run date to write or resume (default: today, IST)")
    crawl_cmd.add_argument("--locality", action="append", choices=[loc.slug for loc in LOCALITIES])
    crawl_cmd.add_argument("--keyword", action="append", choices=list(KEYWORDS))
    export_cmd = sub.add_parser("export", help="write the CSV, coverage report and raw samples")
    export_cmd.add_argument("--date", type=_iso_date, help="run date to export (default: today, IST)")
    return parser


def _setup_logging(run_date: str | None = None) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if run_date:
        log_path = RawStore(DATA_DIR).run_dir(run_date) / "crawl.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_path, encoding="utf-8"))
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers
    )
    for noisy in ("httpx", "httpx2", "httpcore", "mcp"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


async def _login() -> int:
    async with open_session() as session:
        listing = await session.list_tools()
    print("Logged in. Server tools:", ", ".join(sorted(t.name for t in listing.tools)))
    print(f"Token stored under {TOKEN_DIR} (outside the repo).")
    return 0


async def _check() -> int:
    ok = True
    http_status = HttpStatusLog()
    async with open_session(http_status=http_status) as session:
        listing = await session.list_tools()
        tools_by_name = {t.name: t for t in listing.tools}
        for name, params in EXPECTED_TOOLS.items():
            tool = tools_by_name.get(name)
            found = set((tool.input_schema or {}).get("properties", {})) if tool else set()
            good = tool is not None and params <= found
            ok = ok and good
            print(f"{'ok ' if good else 'BAD'} {name}: expects {sorted(params)}, server has {sorted(found)}")
        # Does a fresh session already have a store? Tells us if the location binding is per session.
        probe = await ZeptoTools(session, http_status=http_status).call(
            TOOL_SEARCH, {"query": "protein bar", "pageNumber": 0}
        )
        print("search before any location bind ->", probe.text[:120].replace("\n", " "))
    return 0 if ok else 1


async def _crawl(run_date: str, locality_slugs: Sequence[str] | None, keywords: Sequence[str] | None) -> int:
    localities = [loc for loc in LOCALITIES if not locality_slugs or loc.slug in locality_slugs]
    chosen = [kw for kw in KEYWORDS if not keywords or kw in keywords]

    @asynccontextmanager
    async def open_tools() -> AsyncIterator[Tools]:
        http_status = HttpStatusLog()
        async with open_session(http_status=http_status) as session:
            yield ZeptoTools(session, http_status=http_status)

    async def job(tools: Tools) -> list[SearchOutcome]:
        return await crawl(tools, RawStore(DATA_DIR), run_date, localities, chosen)

    outcomes = await run_resiliently(open_tools, job)
    for o in outcomes:
        print(f"{o.status:<9} {o.locality_slug:<26} {o.keyword:<15} rows={o.rows} {o.note}")
    statuses = [o.status for o in outcomes]
    print(f"{statuses.count('complete')}/{len(outcomes)} searches complete for {run_date}")
    return 0 if statuses.count("complete") == len(outcomes) else 1


def main(argv: Sequence[str] | None = None) -> int:
    configure_stdio()
    args = build_parser().parse_args(argv)
    run_date = getattr(args, "date", None) or run_date_for(datetime.now(UTC))
    _setup_logging(run_date if args.command == "crawl" else None)
    try:
        if args.command == "login":
            return asyncio.run(_login())
        if args.command == "check":
            return asyncio.run(_check())
        if args.command == "crawl":
            return asyncio.run(_crawl(run_date, args.locality, args.keyword))
        summary = export_run(RawStore(DATA_DIR), run_date, OUTPUT_DIR)
        print(f"CSV: {summary.csv_path} ({summary.rows} rows)")
        done = f"{summary.searches_complete}/{summary.searches_total} complete"
        print(f"Coverage: {summary.coverage_path} ({done})")
        return 0
    except Exception as exc:
        # Errors raised inside the MCP session arrive wrapped in exception groups.
        auth = auth_failure(exc)
        if auth is not None:
            print(
                f"Login problem: {auth}\nRun `python -m zepto_crawl login`, then rerun this command.",
                file=sys.stderr,
            )
            return 2
        refusing = find_error(exc, ServerRefusingError)
        if refusing is not None:
            print(
                f"Stopped: Zepto kept refusing calls ({refusing}).\n"
                "Saved pages are kept; rerun the same command later to resume.",
                file=sys.stderr,
            )
            return 3
        raise
    except KeyboardInterrupt:
        print("Interrupted. Saved pages are kept; rerun the same command to resume.", file=sys.stderr)
        return 130
