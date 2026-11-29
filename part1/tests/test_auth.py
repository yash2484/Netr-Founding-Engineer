import asyncio
import socket

import anyio
import pytest
from mcp import ClientSession
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from mcp.types import CallToolResult

from zepto_crawl.auth import FileTokenStorage, SchemaTolerantSession, wait_for_callback
from zepto_crawl.client import AuthError

pytestmark = pytest.mark.anyio


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


async def hit(port: int, path: str) -> str:
    for _ in range(100):
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            break
        except OSError:
            await asyncio.sleep(0.02)
    writer.write(f"GET {path} HTTP/1.1\r\nHost: localhost\r\n\r\n".encode())
    await writer.drain()
    status = (await reader.readline()).decode()
    writer.close()
    return status


async def test_file_token_storage_roundtrip(tmp_path):
    storage = FileTokenStorage(tmp_path / "tokens")
    assert await storage.get_tokens() is None
    assert await storage.get_client_info() is None
    await storage.set_tokens(
        OAuthToken(access_token="a", refresh_token="r", expires_in=60, scope="tools:read")
    )
    await storage.set_client_info(
        OAuthClientInformationFull(client_id="cid", redirect_uris=["http://localhost:33418/callback"])
    )
    again = FileTokenStorage(tmp_path / "tokens")
    assert (await again.get_tokens()).refresh_token == "r"
    assert (await again.get_client_info()).client_id == "cid"


async def test_callback_returns_code_and_state():
    port = free_port()
    task = asyncio.create_task(wait_for_callback(port, timeout_s=5))
    assert (await hit(port, "/favicon.ico")).startswith("HTTP/1.1 404")
    assert (await hit(port, "/callback?code=abc&state=xyz")).startswith("HTTP/1.1 200")
    result = await task
    assert (result.code, result.state) == ("abc", "xyz")


async def test_callback_rejects_error_param():
    port = free_port()
    task = asyncio.create_task(wait_for_callback(port, timeout_s=5))
    await hit(port, "/callback?error=access_denied")
    with pytest.raises(AuthError):
        await task


async def test_callback_times_out():
    with pytest.raises(AuthError):
        await wait_for_callback(free_port(), timeout_s=0.2)


def offline_session() -> SchemaTolerantSession:
    send, receive = anyio.create_memory_object_stream(1)
    return SchemaTolerantSession(receive, send)


async def test_schema_mismatch_is_tolerated(monkeypatch):
    # Seen live: Zepto's own get_product_details reply broke its declared output schema for some products.
    async def strict(self, name, result):
        raise RuntimeError(
            f"Invalid structured content returned by tool {name}: None is not of type 'string'"
        )

    monkeypatch.setattr(ClientSession, "validate_tool_result", strict)
    session = offline_session()
    await session.validate_tool_result("get_product_details", CallToolResult(content=[]))


async def test_other_validation_errors_still_raise(monkeypatch):
    async def strict(self, name, result):
        raise RuntimeError(f"Tool {name} has an output schema but did not return structured content")

    monkeypatch.setattr(ClientSession, "validate_tool_result", strict)
    with pytest.raises(RuntimeError):
        await offline_session().validate_tool_result("search_products", CallToolResult(content=[]))
