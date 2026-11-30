import json
from datetime import UTC, datetime

import httpx2
import pytest
from mcp import ClientSession
from mcp.client.auth import OAuthTokenError
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult, TextContent

from zepto_crawl.client import (
    AuthError,
    HttpStatusLog,
    ServerRefusingError,
    ToolCallFailed,
    ToolNotAllowedError,
    ZeptoTools,
    auth_failure,
)
from zepto_crawl.config import MCP_URL

pytestmark = pytest.mark.anyio


def ok(*texts: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=t) for t in texts])


def tool_error(text: str = "upstream failed") -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=text)], is_error=True)


def mcp_server(tool_replies: list) -> httpx2.MockTransport:
    """Just enough streamable-HTTP MCP to reach tools/call; each reply is a text or a raw httpx2 response."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.method != "POST":
            return httpx2.Response(405)
        body = json.loads(request.content)
        if "id" not in body:
            return httpx2.Response(202)
        if body["method"] == "initialize":
            result = {
                "protocolVersion": body["params"]["protocolVersion"],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "fake", "version": "0"},
            }
        elif body["method"] == "tools/list":
            result = {"tools": [{"name": "search_products", "inputSchema": {"type": "object"}}]}
        else:
            reply = tool_replies.pop(0)
            if isinstance(reply, httpx2.Response):
                return reply
            result = {"content": [{"type": "text", "text": reply}], "isError": False}
        return httpx2.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": result})

    return httpx2.MockTransport(handler)


async def call_over_http(tool_replies: list, t: "FakeTime") -> str:
    """One search_products call through the real SDK client stack, the way open_session wires it."""
    status = HttpStatusLog()
    async with (
        httpx2.AsyncClient(transport=mcp_server(tool_replies), event_hooks={"response": [status]}) as http,
        streamable_http_client(MCP_URL, http_client=http) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        client = ZeptoTools(session, http_status=status, clock=t.clock, sleep=t.sleep, jitter=lambda: 0.0)
        return (await client.call("search_products", {"query": "chips"})).text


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


async def test_retry_after_honored_through_real_transport():
    # mcp 2.3.0 turns a 429 into a bare JSON-RPC error; only the response hook still sees the header.
    t = FakeTime()
    text = await call_over_http([httpx2.Response(429, headers={"Retry-After": "7"}), "good"], t)
    assert text == "good"
    assert t.sleeps == [7.0]


async def test_http_401_through_real_transport_is_auth_error():
    t = FakeTime()
    with pytest.raises(Exception) as info:
        await call_over_http([httpx2.Response(401), "never"], t)
    assert isinstance(auth_failure(info.value), AuthError)
    assert t.sleeps == []


async def test_stops_after_repeated_failed_calls():
    t = FakeTime()
    session = FakeSession(*[tool_error()] * 8)
    client = ZeptoTools(
        session, max_attempts=2, max_failed_calls_in_a_row=3, clock=t.clock, sleep=t.sleep, jitter=lambda: 0.0
    )
    for _ in range(2):
        with pytest.raises(ToolCallFailed):
            await client.call("get_product_details", {"product_variant_id": "v"})
    with pytest.raises(ServerRefusingError):
        await client.call("get_product_details", {"product_variant_id": "v"})
    assert len(session.calls) == 6


async def test_success_resets_failed_call_streak():
    t = FakeTime()
    session = FakeSession(tool_error(), ok("good"), tool_error(), tool_error())
    client = ZeptoTools(
        session, max_attempts=1, max_failed_calls_in_a_row=2, clock=t.clock, sleep=t.sleep, jitter=lambda: 0.0
    )
    with pytest.raises(ToolCallFailed):
        await client.call("search_products", {"query": "chips"})
    await client.call("search_products", {"query": "chips"})
    with pytest.raises(ToolCallFailed):
        await client.call("search_products", {"query": "chips"})
    with pytest.raises(ServerRefusingError):
        await client.call("search_products", {"query": "chips"})


def test_auth_failure_finds_sdk_oauth_error_in_group():
    found = auth_failure(ExceptionGroup("session", [RuntimeError("x"), OAuthTokenError("refresh failed")]))
    assert isinstance(found, AuthError)
    assert "refresh failed" in str(found)
    assert auth_failure(ExceptionGroup("session", [RuntimeError("x")])) is None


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


async def test_joins_text_content():
    response = await tools(FakeSession(ok("first", "second")), FakeTime()).call(
        "get_location_serviceability", {"latitude": 1.0, "longitude": 2.0}
    )
    assert response.text == "first\nsecond"
