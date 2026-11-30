from contextlib import asynccontextmanager

import httpx2
import pytest
from mcp.client.auth import OAuthTokenError

from zepto_crawl.client import AuthError
from zepto_crawl.crawler import SearchOutcome
from zepto_crawl.runner import run_resiliently

pytestmark = pytest.mark.anyio


def outcome(status: str) -> SearchOutcome:
    return SearchOutcome("koramangala-5th-block", "chips", status, 1, 0)


class Harness:
    """Scripted job: each item is either a list of outcomes to return or an exception to raise."""

    def __init__(self, *script) -> None:
        self.script = list(script)
        self.opens = 0
        self.sleeps: list[float] = []

    @asynccontextmanager
    async def open_tools(self):
        self.opens += 1
        yield object()

    async def job(self, tools):
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)

    async def run(self):
        return await run_resiliently(self.open_tools, self.job, wait_s=30.0, sleep=self.sleep)


def dropped() -> ExceptionGroup:
    return ExceptionGroup("session task group", [httpx2.ConnectError("All connection attempts failed")])


async def test_reconnects_after_connection_loss():
    h = Harness(dropped(), [outcome("complete")])
    assert [o.status for o in await h.run()] == ["complete"]
    assert (h.opens, h.sleeps) == (2, [30.0])


async def test_reruns_once_more_when_searches_failed():
    h = Harness([outcome("failed")], [outcome("complete")])
    assert [o.status for o in await h.run()] == ["complete"]
    assert h.opens == 2


async def test_truncated_searches_are_not_rerun():
    h = Harness([outcome("truncated")])
    assert [o.status for o in await h.run()] == ["truncated"]
    assert h.opens == 1


async def test_auth_error_inside_group_is_raised():
    h = Harness(ExceptionGroup("session task group", [AuthError("expired")]), [outcome("complete")])
    with pytest.raises(AuthError):
        await h.run()
    assert h.opens == 1


async def test_sdk_oauth_error_inside_group_becomes_auth_error():
    h = Harness(ExceptionGroup("session task group", [OAuthTokenError("code exchange failed")]))
    with pytest.raises(AuthError, match="code exchange failed"):
        await h.run()
    assert h.opens == 1


async def test_other_errors_are_raised():
    h = Harness(ValueError("bug"), [outcome("complete")])
    with pytest.raises(ValueError):
        await h.run()
    assert h.opens == 1


async def test_gives_up_after_max_tries():
    h = Harness(*[dropped() for _ in range(5)])
    with pytest.raises(ExceptionGroup):
        await h.run()
    assert (h.opens, h.sleeps) == (5, [30.0, 60.0, 90.0, 120.0])
