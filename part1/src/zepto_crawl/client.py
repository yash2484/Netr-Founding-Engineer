"""The one door every MCP tool call goes through.

It refuses any tool outside the read-only allowlist, keeps calls at least MIN_INTERVAL_S apart,
retries transient failures with backoff (honouring Retry-After), stops at once on a login
problem instead of retrying it, and stops the whole run when Zepto keeps refusing calls.
"""

import asyncio
import logging
import random
import time
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any, Protocol, TypeVar

import httpx2
from mcp.client.auth import OAuthFlowError

from .config import ALLOWED_TOOLS, MCP_URL, MIN_INTERVAL_S

log = logging.getLogger(__name__)

_E = TypeVar("_E", bound=BaseException)

# OAuthTokenError and OAuthRegistrationError subclass OAuthFlowError.
_AUTH_ERRORS = (OAuthFlowError,)


class ToolNotAllowedError(RuntimeError):
    """A tool outside the read-only allowlist was requested."""


class ToolCallFailed(RuntimeError):
    """A tool call kept failing after every retry."""


class AuthError(RuntimeError):
    """The login is missing, expired or refused. Run `python -m zepto_crawl login`."""


class ServerRefusingError(RuntimeError):
    """Several calls in a row failed after every retry, so Zepto is refusing us; stop the run.

    Deliberately not a ToolCallFailed: the crawl skips past a single failed call, but must not skip
    past this one.
    """


@dataclass(frozen=True)
class ToolResponse:
    text: str
    is_error: bool
    structured_content: Any
    fetched_at: str


class Tools(Protocol):
    async def call(self, tool: str, arguments: dict[str, Any]) -> ToolResponse: ...


class ToolSession(Protocol):
    async def call_tool(
        self, name: str, arguments: dict[str, Any] | None = None, read_timeout_seconds: float | None = None
    ) -> Any: ...


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _walk(exc: BaseException) -> Iterator[BaseException]:
    """Yield an exception, its causes/contexts and any exceptions grouped inside it."""
    seen: set[int] = set()
    stack = [exc]
    while stack:
        current = stack.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        yield current
        if isinstance(current, BaseExceptionGroup):
            stack.extend(current.exceptions)
        for linked in (current.__cause__, current.__context__):
            if linked is not None:
                stack.append(linked)


def find_error(exc: BaseException, kind: type[_E]) -> _E | None:
    """The first exception of this kind anywhere in the tree (groups, causes, contexts)."""
    return next((item for item in _walk(exc) if isinstance(item, kind)), None)


def auth_failure(exc: BaseException) -> AuthError | None:
    """Our AuthError, or the SDK's own OAuth error turned into one, if the tree holds either."""
    for item in _walk(exc):
        if isinstance(item, AuthError):
            return item
        if isinstance(item, _AUTH_ERRORS):
            return AuthError(f"login failed: {item}")
    return None


def parse_retry_after(raw: str | None, now: datetime | None = None) -> float | None:
    """Retry-After as seconds: either a number of seconds or an HTTP date."""
    if not raw:
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return None
    return max(0.0, (when - (now or _utc_now())).total_seconds())


class HttpStatusLog:
    """Status and Retry-After of the latest POST to the MCP endpoint, fed by an httpx2 response hook.

    mcp 2.3.0 turns any HTTP status >= 400 into a bare JSON-RPC error with no status or headers, so
    this hook is the only place a 429's Retry-After or a final 401 can still be seen.
    """

    def __init__(self, url: str = MCP_URL) -> None:
        self._url = url.rstrip("/")
        self.status: int | None = None
        self.retry_after: float | None = None

    def reset(self) -> None:
        self.status = None
        self.retry_after = None

    async def __call__(self, response: httpx2.Response) -> None:
        request = response.request
        if request.method != "POST" or str(request.url).rstrip("/") != self._url:
            return
        self.status = response.status_code
        self.retry_after = parse_retry_after(response.headers.get("retry-after"))


class ZeptoTools:
    def __init__(
        self,
        session: ToolSession,
        *,
        min_interval_s: float = MIN_INTERVAL_S,
        max_attempts: int = 4,
        backoff_base_s: float = 5.0,
        read_timeout_s: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        now: Callable[[], datetime] = _utc_now,
        jitter: Callable[[], float] = random.random,
        http_status: HttpStatusLog | None = None,
        max_failed_calls_in_a_row: int = 5,
    ) -> None:
        self._session = session
        self._min_interval_s = min_interval_s
        self._max_attempts = max_attempts
        self._backoff_base_s = backoff_base_s
        self._read_timeout_s = read_timeout_s
        self._clock = clock
        self._sleep = sleep
        self._now = now
        self._jitter = jitter
        self._http_status = http_status
        self._max_failed_in_a_row = max_failed_calls_in_a_row
        self._failed_in_a_row = 0
        self._last_end: float | None = None

    async def call(self, tool: str, arguments: dict[str, Any]) -> ToolResponse:
        if tool not in ALLOWED_TOOLS:
            raise ToolNotAllowedError(f"refusing to call {tool!r}: not in the read-only allowlist")

        last_problem = ""
        for attempt in range(1, self._max_attempts + 1):
            await self._wait_for_slot()
            started = self._clock()
            retry_after: float | None = None
            if self._http_status is not None:
                self._http_status.reset()
            try:
                result = await self._session.call_tool(
                    tool, arguments, read_timeout_seconds=self._read_timeout_s
                )
            except Exception as exc:
                self._last_end = self._clock()
                status = self._http_status.status if self._http_status is not None else None
                problem = auth_failure(exc)
                if problem is not None or status == 401:
                    raise AuthError(
                        f"{tool}: login failed or expired ({problem or exc}); run `login`"
                    ) from exc
                if self._http_status is not None:
                    retry_after = self._http_status.retry_after
                last_problem = f"{type(exc).__name__}: {exc}" + (f" (HTTP {status})" if status else "")
            else:
                self._last_end = self._clock()
                text = "\n".join(
                    block.text for block in result.content if getattr(block, "type", None) == "text"
                )
                if not result.is_error:
                    self._failed_in_a_row = 0
                    log.info(
                        "%s %s ok (attempt %d, %.1fs)", tool, arguments, attempt, self._last_end - started
                    )
                    return ToolResponse(
                        text=text,
                        is_error=False,
                        structured_content=result.structured_content,
                        fetched_at=self._now().isoformat(timespec="seconds").replace("+00:00", "Z"),
                    )
                last_problem = f"tool error: {text[:200]}"

            log.warning("%s %s attempt %d failed: %s", tool, arguments, attempt, last_problem)
            if attempt < self._max_attempts:
                delay = retry_after
                if delay is None:
                    delay = self._backoff_base_s * 2 ** (attempt - 1) * (1 + 0.25 * self._jitter())
                await self._sleep(delay)

        self._failed_in_a_row += 1
        message = f"{tool} {arguments} failed after {self._max_attempts} attempts: {last_problem}"
        if self._failed_in_a_row >= self._max_failed_in_a_row:
            raise ServerRefusingError(f"{self._failed_in_a_row} calls in a row failed; last: {message}")
        raise ToolCallFailed(message)

    async def _wait_for_slot(self) -> None:
        if self._last_end is None:
            return
        remaining = self._min_interval_s - (self._clock() - self._last_end)
        if remaining > 0:
            await self._sleep(remaining)
