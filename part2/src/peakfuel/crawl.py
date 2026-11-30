"""Async, paced HTTP acquisition with persisted finite attempt budgets."""

import asyncio
import json
import logging
import math
import sqlite3
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from peakfuel import db
from peakfuel.quality import Keywords, Stores, validate_page

log = logging.getLogger(__name__)


class Pacer:
    def __init__(
        self,
        rate: float = 10,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if not math.isfinite(rate) or rate <= 0:
            raise ValueError("rate must be finite and positive")
        self.interval = 1 / rate
        self.clock, self.sleep = clock, sleep
        self.next_at = 0.0
        self.blocked_until = 0.0
        self.lock = asyncio.Lock()

    def cooldown(self, seconds: float) -> None:
        self.blocked_until = max(self.blocked_until, self.clock() + seconds)

    async def wait(self) -> None:
        async with self.lock:
            while True:
                delay = max(self.next_at, self.blocked_until) - self.clock()
                if delay <= 0:
                    break
                await self.sleep(delay)
            self.next_at = self.clock() + self.interval


def retry_seconds(value: str | None) -> float:
    try:
        seconds = float(value or "1")
    except ValueError:
        try:
            seconds = (
                parsedate_to_datetime(value or "") - datetime.now(UTC)
            ).total_seconds()
        except (ValueError, TypeError, OverflowError):
            seconds = 1
    return max(0, seconds) if math.isfinite(seconds) else 1


class Crawler:
    def __init__(
        self,
        conn: sqlite3.Connection,
        base_url: str,
        *,
        rate: float = 10,
        concurrency: int = 4,
        client: httpx.AsyncClient | None = None,
        pacer: Pacer | None = None,
    ) -> None:
        if concurrency < 1:
            raise ValueError("concurrency must be positive")
        self.conn, self.base_url = conn, base_url.rstrip("/")
        self.client = client
        self.pacer = pacer or Pacer(rate)
        self.slots = asyncio.Semaphore(concurrency)

    async def run(
        self, start: str | None = None, end: str | None = None
    ) -> dict[str, Any]:
        source = self.conn.execute(
            "SELECT value FROM metadata WHERE key='base_url'"
        ).fetchone()
        if source and source[0] != self.base_url:
            raise ValueError("database source differs; use a new database")
        with self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO metadata VALUES ('base_url',?)",
                (self.base_url,),
            )
        db.resume(self.conn)
        saved = self.conn.execute(
            "SELECT value FROM metadata WHERE key='cooldown_until'"
        ).fetchone()
        if saved:
            self.pacer.cooldown(max(0, float(saved[0]) - time.time()))
        if self.client is None:
            async with httpx.AsyncClient(follow_redirects=False) as client:
                self.client = client
                try:
                    return await self._run(start, end)
                finally:
                    self.client = None
        return await self._run(start, end)

    async def _run(self, start: str | None, end: str | None) -> dict[str, Any]:
        config = dict(self.conn.execute("SELECT key,value FROM metadata"))
        if "start" not in config:
            if start is None or end is None:
                raise ValueError("start and end required for new database")
            stores = Stores.model_validate(await self._catalog("/v1/stores"))
            keywords = Keywords.model_validate(await self._catalog("/v1/keywords"))
            db.initialize(
                self.conn,
                [s.model_dump() for s in stores.stores],
                [k.model_dump() for k in keywords.keywords],
                start,
                end,
                self.base_url,
            )
        elif (
            config["base_url"] != self.base_url
            or (start is not None and start != config["start"])
            or (end is not None and end != config["end"])
        ):
            raise ValueError("database scope/source differs; use a new database")
        tasks = [
            asyncio.create_task(self._store(row[0]))
            for row in self.conn.execute(
                "SELECT store_id FROM stores WHERE store_id=canonical_id "
                "ORDER BY store_id"
            ).fetchall()
        ]
        try:
            await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        return db.status(self.conn)

    async def _request(
        self,
        endpoint: str,
        cell: int | None = None,
        page: int | None = None,
        params: dict[str, str | int] | None = None,
    ) -> tuple[int, httpx.Response | None, str | None]:
        assert self.client is not None
        async with self.slots:
            await self.pacer.wait()
            attempt = db.begin_attempt(self.conn, cell, page, endpoint)
            try:
                timeout = 10.0 if params and params.get("store") == "S10" else 5.0
                result = await self.client.get(
                    self.base_url + endpoint, params=params, timeout=timeout
                )
                error = (
                    None if result.status_code == 200 else f"http_{result.status_code}"
                )
                delay = (
                    retry_seconds(result.headers.get("Retry-After"))
                    if result.status_code == 429
                    else None
                )
                if delay is not None:
                    self.pacer.cooldown(delay)
                    with self.conn:
                        self.conn.execute(
                            "INSERT INTO metadata VALUES ('cooldown_until',?) "
                            "ON CONFLICT(key) DO UPDATE SET "
                            "value=MAX(CAST(value AS REAL),"
                            "CAST(excluded.value AS REAL))",
                            (str(time.time() + delay),),
                        )
                db.finish_attempt(
                    self.conn, attempt, result.status_code, result.content, error, delay
                )
                log.info(
                    "attempt=%s cell=%s page=%s status=%s",
                    attempt,
                    cell,
                    page,
                    result.status_code,
                )
                return attempt, result, error
            except asyncio.CancelledError:
                db.finish_attempt(self.conn, attempt, None, None, "interrupted")
                with self.conn:
                    self.conn.execute(
                        "UPDATE attempts SET outcome='interrupted' WHERE id=?",
                        (attempt,),
                    )
                raise
            except httpx.RequestError as exc:
                error = (
                    "timeout"
                    if isinstance(exc, httpx.TimeoutException)
                    else "transport"
                )
                db.finish_attempt(self.conn, attempt, None, None, error)
                log.warning(
                    "attempt=%s cell=%s page=%s error=%s", attempt, cell, page, error
                )
                return attempt, None, error

    async def _catalog(self, endpoint: str) -> Any:
        # Reuse received catalogs even if stopped between the two endpoints.
        model = Stores if endpoint == "/v1/stores" else Keywords
        prior = self.conn.execute(
            "SELECT id,body FROM attempts WHERE endpoint=? AND cell_id IS NULL "
            "AND outcome='received' ORDER BY id DESC LIMIT 1",
            (endpoint,),
        ).fetchone()
        if prior:
            try:
                body = json.loads(prior[1])
                model.model_validate(body)
                return body
            except ValueError:
                db.finish_attempt(self.conn, prior[0], 200, prior[1], "invalid_catalog")
        last = self.conn.execute(
            "SELECT status_code FROM attempts WHERE endpoint=? AND cell_id IS NULL "
            "ORDER BY id DESC LIMIT 1",
            (endpoint,),
        ).fetchone()
        if (
            last
            and last[0] is not None
            and 400 <= last[0] < 500
            and last[0] not in (408, 429)
        ):
            raise RuntimeError(f"catalog permanent failure: {endpoint}")
        used = self.conn.execute(
            "SELECT count(*) FROM attempts WHERE endpoint=? AND cell_id IS NULL",
            (endpoint,),
        ).fetchone()[0]
        for number in range(used, 3):
            attempt, result, error = await self._request(endpoint)
            if error is None and result is not None:
                try:
                    body = result.json()
                    model.model_validate(body)
                    return body
                except ValueError:
                    db.finish_attempt(
                        self.conn, attempt, 200, result.content, "invalid_catalog"
                    )
                    log.warning(
                        "validation rejected attempt=%s reason=invalid_catalog", attempt
                    )
            if (
                result is not None
                and result.status_code != 200
                and result.status_code not in (408, 429)
                and result.status_code < 500
            ):
                break
            if number < 2 and (result is None or result.status_code != 429):
                await self.pacer.sleep(min(2**number, 4))
        raise RuntimeError(f"catalog unavailable or retry budget exhausted: {endpoint}")

    async def _store(self, store: str) -> None:
        # One worker per store isolates S10's eight-second stalls from other stores.
        cells = self.conn.execute(
            "SELECT * FROM cells WHERE store_id=? ORDER BY day,keyword", (store,)
        ).fetchall()
        for cell in cells:
            while True:
                pending = self.conn.execute(
                    "SELECT page FROM pages WHERE cell_id=? "
                    "AND state IN ('pending','running') ORDER BY page LIMIT 1",
                    (cell["id"],),
                ).fetchone()
                if pending is None:
                    break
                await self._page(dict(cell), pending[0])

    def _accept_received(
        self, cell: dict[str, Any], number: int, attempt: int, raw: bytes
    ) -> str | None:
        try:
            body = json.loads(raw)
            if (
                isinstance(body, dict)
                and body.get("results") == []
                and "total" not in body
            ):
                error = "soft_empty"
            else:
                validated = validate_page(
                    body, cell["store_id"], cell["keyword"], cell["day"], number
                )
                db.accept(self.conn, cell["id"], validated, attempt)
                return None
        except ValueError:
            error = "invalid_response"
        db.finish_attempt(self.conn, attempt, 200, raw, error)
        log.warning("validation rejected attempt=%s reason=%s", attempt, error)
        return error

    async def _page(self, cell: dict[str, Any], number: int) -> None:
        cell_id = cell["id"]
        received = self.conn.execute(
            "SELECT id,body FROM attempts WHERE cell_id=? AND page=? "
            "AND status_code=200 AND outcome='received' ORDER BY id",
            (cell_id, number),
        ).fetchall()
        for saved in received:
            if self._accept_received(cell, number, saved["id"], saved["body"]) is None:
                return
        last = self.conn.execute(
            "SELECT error FROM attempts WHERE cell_id=? AND page=? "
            "ORDER BY id DESC LIMIT 1",
            (cell_id, number),
        ).fetchone()
        error = last[0] if last else "interrupted"
        if (
            error
            and error.startswith("http_4")
            and error not in ("http_408", "http_429")
        ):
            db.fail_page(self.conn, cell_id, number, f"permanent:{error}")
            return
        for used in range(db.page_budget(self.conn, cell_id, number), 3):
            attempt, result, error = await self._request(
                "/v1/search",
                cell_id,
                number,
                {
                    "store": cell["store_id"],
                    "keyword": cell["keyword"],
                    "day": cell["day"],
                    "page": number,
                },
            )
            if error is None and result is not None:
                error = self._accept_received(cell, number, attempt, result.content)
                if error is None:
                    return
            if (
                result is not None
                and result.status_code != 200
                and result.status_code not in (408, 429)
                and result.status_code < 500
            ):
                db.fail_page(self.conn, cell_id, number, f"permanent:{error}")
                return
            if used < 2 and (result is None or result.status_code != 429):
                await self.pacer.sleep(min(2**used, 4))
        db.fail_page(self.conn, cell_id, number, f"transient_exhausted:{error}")
