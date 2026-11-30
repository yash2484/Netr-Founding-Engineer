"""Keep a long crawl alive across dropped connections.

Everything the crawl fetches is saved as it goes, so the safe response to a lost connection is to
wait, open a fresh session and run the same crawl again: finished searches are skipped and
unfinished ones continue from their next unsaved page. Login problems stop at once.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager

import anyio
import httpx2

from .client import AuthError, Tools, _walk
from .crawler import SearchOutcome

log = logging.getLogger(__name__)

_CONNECTION_ERRORS = (
    httpx2.TransportError,
    OSError,
    anyio.ClosedResourceError,
    anyio.BrokenResourceError,
    anyio.EndOfStream,
)


def is_connection_loss(exc: BaseException) -> bool:
    return any(isinstance(item, _CONNECTION_ERRORS) for item in _walk(exc))


async def run_resiliently(
    open_tools: Callable[[], AbstractAsyncContextManager[Tools]],
    job: Callable[[Tools], Awaitable[list[SearchOutcome]]],
    *,
    max_tries: int = 5,
    wait_s: float = 30.0,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> list[SearchOutcome]:
    """Run the crawl, reconnecting after a dropped connection and re-running failed searches.

    Truncated searches are not re-run: they hit the page cap and would stop there again.
    """
    outcomes: list[SearchOutcome] = []
    for attempt in range(1, max_tries + 1):
        try:
            async with open_tools() as tools:
                outcomes = await job(tools)
        except Exception as exc:
            auth = next((item for item in _walk(exc) if isinstance(item, AuthError)), None)
            if auth is not None:
                raise auth from exc
            if not is_connection_loss(exc) or attempt == max_tries:
                raise
            log.warning(
                "connection lost (%s); reconnecting and resuming (try %d/%d)", exc, attempt, max_tries
            )
        else:
            failed = [o for o in outcomes if o.status == "failed"]
            if not failed or attempt == max_tries:
                return outcomes
            log.warning("%d searches failed; running the crawl again for them (try %d)", len(failed), attempt)
        await sleep(wait_s * attempt)
    return outcomes
