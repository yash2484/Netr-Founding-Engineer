"""The one door every MCP tool call goes through.

It refuses any tool outside the read-only allowlist, keeps calls at least MIN_INTERVAL_S apart,
retries transient failures with backoff (honouring Retry-After), and stops at once on a login
problem instead of retrying it.
"""

import asyncio
import logging
import random
import time
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from mcp.client.auth import OAuthFlowError, OAuthRegistrationError, OAuthTokenError

from .config import ALLOWED_TOOLS, MIN_INTERVAL_S

log = logging.getLogger(__name__)

_AUTH_ERRORS = (OAuthFlowError, OAuthTokenError, OAuthRegistrationError)


class ToolNotAllowedError(RuntimeError):
    """A tool outside the read-only allowlist was requested."""


class ToolCallFailed(RuntimeError):
    """A tool call kept failing after every retry."""


class AuthError(RuntimeError):
    """The login is missing, expired or refused. Run `python -m zepto_crawl login`."""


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


def _status_and_retry_after(exc: BaseException) -> tuple[int | None, float | None]:
    for item in _walk(exc):
        response = getattr(item, "response", None)
        status = getattr(response, "status_code", None)
        if status is None:
            continue
        headers = getattr(response, "headers", {}) or {}
        raw = headers.get("Retry-After") or headers.get("retry-after")
        try:
            retry_after = float(raw) if raw is not None else None
        except ValueError:
            retry_after = None
        return status, retry_after
    return None, None


def _is_auth_failure(exc: BaseException) -> bool:
    if any(isinstance(item, _AUTH_ERRORS) for item in _walk(exc)):
        return True
    status, _ = _status_and_retry_after(exc)
    return status == 401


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
        self._last_end: float | None = None

    async def call(self, tool: str, arguments: dict[str, Any]) -> ToolResponse:
        if tool not in ALLOWED_TOOLS:
            raise ToolNotAllowedError(f"refusing to call {tool!r}: not in the read-only allowlist")

        last_problem = ""
        for attempt in range(1, self._max_attempts + 1):
            await self._wait_for_slot()
            started = self._clock()
            retry_after: float | None = None
            try:
                result = await self._session.call_tool(
                    tool, arguments, read_timeout_seconds=self._read_timeout_s
                )
            except Exception as exc:
                self._last_end = self._clock()
                if _is_auth_failure(exc):
                    raise AuthError(f"{tool}: login failed or expired ({exc}); run `login`") from exc
                _, retry_after = _status_and_retry_after(exc)
                last_problem = f"{type(exc).__name__}: {exc}"
            else:
                self._last_end = self._clock()
                text = "\n".join(
                    block.text for block in result.content if getattr(block, "type", None) == "text"
                )
                if not result.is_error:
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

        raise ToolCallFailed(f"{tool} {arguments} failed after {self._max_attempts} attempts: {last_problem}")

    async def _wait_for_slot(self) -> None:
        if self._last_end is None:
            return
        remaining = self._min_interval_s - (self._clock() - self._last_end)
        if remaining > 0:
            await self._sleep(remaining)
