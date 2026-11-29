from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from mcp.client.auth import OAuthTokenError
from mcp.types import CallToolResult, TextContent

from zepto_crawl.client import AuthError, ToolCallFailed, ToolNotAllowedError, ZeptoTools

pytestmark = pytest.mark.anyio


def ok(*texts: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=t) for t in texts])


def tool_error(text: str = "upstream failed") -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=text)], is_error=True)


class HTTPError(Exception):
    def __init__(self, status: int, retry_after: str | None = None) -> None:
        super().__init__(f"HTTP {status}")
        headers = {"Retry-After": retry_after} if retry_after else {}
        self.response = SimpleNamespace(status_code=status, headers=headers)


class FakeSession:
    def __init__(self, *script) -> None:
        self.script = list(script)
        self.calls: list[tuple[str, dict]] = []

    async def call_tool(self, name, arguments=None, read_timeout_seconds=None):
        self.calls.append((name, arguments))
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


class FakeTime:
    def __init__(self) -> None:
        self.now = 100.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def tools(session: FakeSession, t: FakeTime) -> ZeptoTools:
    return ZeptoTools(
        session,
        clock=t.clock,
        sleep=t.sleep,
        jitter=lambda: 0.0,
        now=lambda: datetime(2026, 11, 29, 10, 0, 0, tzinfo=UTC),
    )


async def test_refuses_non_allowlisted_tool():
    session = FakeSession(ok("{}"))
    with pytest.raises(ToolNotAllowedError):
        await tools(session, FakeTime()).call("update_cart", {})
    assert session.calls == []


async def test_spacing_enforced():
    t = FakeTime()
    client = tools(FakeSession(ok("a"), ok("b")), t)
    await client.call("search_products", {"query": "chips"})
    t.now += 0.5
    await client.call("search_products", {"query": "chips", "pageNumber": 1})
    assert t.sleeps == [2.5]


async def test_retries_is_error_then_succeeds():
    t = FakeTime()
    session = FakeSession(tool_error(), ok("good"))
    response = await tools(session, t).call("search_products", {"query": "chips"})
    assert response.text == "good"
    assert response.is_error is False
    assert response.fetched_at == "2026-11-29T10:00:00Z"
    assert len(session.calls) == 2
    assert t.sleeps == [5.0]


async def test_honors_retry_after():
    t = FakeTime()
    session = FakeSession(ExceptionGroup("task group", [HTTPError(429, retry_after="12")]), ok("good"))
    await tools(session, t).call("search_products", {"query": "chips"})
    assert t.sleeps == [12.0]


async def test_gives_up_after_max_attempts():
    t = FakeTime()
    session = FakeSession(tool_error(), RuntimeError("boom"), tool_error(), tool_error())
    with pytest.raises(ToolCallFailed):
        await tools(session, t).call("search_products", {"query": "chips"})
    assert len(session.calls) == 4
    assert t.sleeps == [5.0, 10.0, 20.0]


async def test_auth_error_not_retried():
    t = FakeTime()
    session = FakeSession(OAuthTokenError("refresh failed"), ok("never"))
    with pytest.raises(AuthError):
        await tools(session, t).call("search_products", {"query": "chips"})
    assert len(session.calls) == 1
    assert t.sleeps == []


async def test_http_401_is_auth_error():
    session = FakeSession(ExceptionGroup("task group", [HTTPError(401)]), ok("never"))
    with pytest.raises(AuthError):
        await tools(session, FakeTime()).call("search_products", {"query": "chips"})
    assert len(session.calls) == 1


async def test_joins_text_content():
    response = await tools(FakeSession(ok("first", "second")), FakeTime()).call(
        "get_location_serviceability", {"latitude": 1.0, "longitude": 2.0}
    )
    assert response.text == "first\nsecond"
