"""OAuth login to Zepto's MCP server and the live MCP session.

Uses the flow the server publishes: dynamic client registration, PKCE (S256) and refresh tokens.
The phone number and OTP are typed by a person in the browser; this code never sees them.
Tokens live outside the repo (TOKEN_DIR) and are never printed or logged.
"""

import asyncio
import contextlib
import logging
import webbrowser
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx2
from mcp import ClientSession
from mcp.client.auth import OAuthClientProvider
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import (
    AuthorizationCodeResult,
    OAuthClientInformationFull,
    OAuthClientMetadata,
    OAuthToken,
)
from mcp.types import CallToolResult, Implementation
from pydantic import AnyUrl, BaseModel, ValidationError

from .client import AuthError, HttpStatusLog
from .config import MCP_URL, READ_SCOPES, TOKEN_DIR
from .storage import write_text_atomic

log = logging.getLogger(__name__)

CALLBACK_PORT = 33418
CLIENT_NAME = "zepto-crawl"


class SchemaTolerantSession(ClientSession):
    """Keep replies that break the tool's own declared output schema.

    Seen live: for some products, Zepto's get_product_details reply does not match the output
    schema Zepto declares, and the SDK would discard the whole reply. The crawler's pydantic
    models are the real gate, so a mismatch is logged and the reply kept. Other errors still raise.
    """

    async def validate_tool_result(self, name: str, result: CallToolResult) -> None:
        try:
            await super().validate_tool_result(name, result)
        except RuntimeError as exc:
            if not str(exc).startswith(f"Invalid structured content returned by tool {name}"):
                raise
            log.warning(
                "%s reply does not match its declared output schema; keeping it (%s)", name, str(exc)[:160]
            )


_DONE_PAGE = (
    b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nConnection: close\r\n\r\n"
    b"<p>Zepto login received. You can close this tab and return to the terminal.</p>"
)
_NOT_FOUND = b"HTTP/1.1 404 Not Found\r\nConnection: close\r\n\r\n"


class FileTokenStorage:
    """mcp.client.auth.TokenStorage backed by two JSON files in a private directory."""

    def __init__(self, directory: Path) -> None:
        self.directory = Path(directory)

    def _read(self, name: str, model: type[BaseModel]) -> BaseModel | None:
        path = self.directory / name
        try:
            return model.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValidationError):
            return None

    def _write(self, name: str, value: BaseModel) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        write_text_atomic(self.directory / name, value.model_dump_json(exclude_none=True))

    async def get_tokens(self) -> OAuthToken | None:
        return self._read("tokens.json", OAuthToken)  # type: ignore[return-value]

    async def set_tokens(self, tokens: OAuthToken) -> None:
        self._write("tokens.json", tokens)

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        return self._read("client.json", OAuthClientInformationFull)  # type: ignore[return-value]

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        self._write("client.json", client_info)


async def wait_for_callback(port: int = CALLBACK_PORT, timeout_s: float = 300.0) -> AuthorizationCodeResult:
    """Serve one OAuth redirect on 127.0.0.1:<port>/callback and return its code and state."""
    loop = asyncio.get_running_loop()
    result: asyncio.Future[AuthorizationCodeResult] = loop.create_future()

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            request_line = (await reader.readline()).decode("latin-1")
            parts = request_line.split()
            target = urlsplit(parts[1]) if len(parts) >= 2 else None
            if target is None or target.path != "/callback":
                writer.write(_NOT_FOUND)
                return
            query = parse_qs(target.query)
            writer.write(_DONE_PAGE)
            if result.done():
                return
            if "error" in query:
                result.set_exception(AuthError(f"login refused by Zepto: {query['error'][0]}"))
            elif "code" in query:
                result.set_result(
                    AuthorizationCodeResult(
                        code=query["code"][0],
                        state=query.get("state", [None])[0],
                        iss=query.get("iss", [None])[0],
                    )
                )
            else:
                result.set_exception(AuthError("login redirect carried no code"))
        finally:
            with contextlib.suppress(OSError):
                await writer.drain()
                writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", port)
    try:
        async with asyncio.timeout(timeout_s):
            return await result
    except TimeoutError as exc:
        raise AuthError(f"no login redirect within {timeout_s:.0f}s") from exc
    finally:
        server.close()
        await server.wait_closed()


async def _open_browser(authorization_url: str) -> None:
    print("\nOpen this URL to log in to Zepto (phone number + OTP):\n" + authorization_url + "\n", flush=True)
    webbrowser.open(authorization_url)


def build_oauth_provider(token_dir: Path = TOKEN_DIR, port: int = CALLBACK_PORT) -> OAuthClientProvider:
    return OAuthClientProvider(
        server_url=MCP_URL,
        client_metadata=OAuthClientMetadata(
            client_name=CLIENT_NAME,
            redirect_uris=[AnyUrl(f"http://localhost:{port}/callback")],
            grant_types=["authorization_code", "refresh_token"],
            response_types=["code"],
            scope=READ_SCOPES,
            token_endpoint_auth_method="none",
        ),
        storage=FileTokenStorage(token_dir),
        redirect_handler=_open_browser,
        callback_handler=lambda: wait_for_callback(port),
    )


@asynccontextmanager
async def open_session(
    token_dir: Path = TOKEN_DIR, port: int = CALLBACK_PORT, http_status: HttpStatusLog | None = None
) -> AsyncIterator[ClientSession]:
    """An initialised MCP session; logs in through the browser if no usable token is stored.

    Pass the same HttpStatusLog to ZeptoTools so it can see HTTP status and Retry-After.
    """
    provider = build_oauth_provider(token_dir, port)
    hooks = {"response": [http_status]} if http_status is not None else {}
    async with (
        httpx2.AsyncClient(
            auth=provider, timeout=httpx2.Timeout(30.0, read=300.0), event_hooks=hooks
        ) as http,
        streamable_http_client(MCP_URL, http_client=http) as (read, write),
        SchemaTolerantSession(
            read, write, client_info=Implementation(name=CLIENT_NAME, version="0.1.0")
        ) as session,
    ):
        await session.initialize()
        yield session
