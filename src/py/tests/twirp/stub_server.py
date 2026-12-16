"""A stub HTTP server, and a client shaped like a generated Twirp client to call it

- Server: `StubServer` is a plain HTTP server with no Twirp service or RPCs. It answers every
  POST, whatever its path or body, with the reply its last `set_reply(...)` gave.
- Client helpers: `StubClient` and `AsyncStubClient` have one made-up RPC, `call`, built the way
  generated clients build theirs: on `TwirpClient._make_request` (or the async one), the code
  under test. They do not depend on any actual RPCs or messages, only protobuf's built-in
  `Empty` (in) and `StringValue` (out).
"""
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false

import asyncio
import threading
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import aiohttp
import requests
from google.protobuf.empty_pb2 import Empty
from google.protobuf.wrappers_pb2 import StringValue

from imandrax_api.twirp.async_client import AsyncTwirpClient
from imandrax_api.twirp.client import TwirpClient
from imandrax_api.twirp.context import Context


class StubServer(ThreadingHTTPServer):
    """Answers every POST with the canned reply; it never reads the path or the body"""

    daemon_threads = True
    reply: tuple[int, bytes, dict[str, str], float]
    hits: int = 0
    """How many requests it got"""

    def set_reply(
        self,
        status: int,
        body: bytes = b"",
        headers: dict[str, str] | None = None,
        delay: float = 0,
    ) -> None:
        """Send this reply to every request from now on, after `delay` seconds"""
        self.reply = (status, body, headers or {}, delay)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        assert isinstance(self.server, StubServer)
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.server.hits += 1
        status, body, headers, delay = self.server.reply
        time.sleep(delay)
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


@contextmanager
def serve() -> Generator[StubServer]:
    """A `StubServer` on a free local port, running until the context manager (`with` block) ends"""
    srv = StubServer(("127.0.0.1", 0), _Handler)
    threading.Thread(
        target=srv.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    ).start()
    try:
        yield srv
    finally:
        srv.shutdown()
        srv.server_close()


# Client helpers
# ==============

RPC_PATH = "/test.Stub/call"
"""The made-up RPC's path; the stub answers any path the same"""


class StubClient(TwirpClient):
    def call(self, *, ctx: Context, request: Empty, **kwargs: Any) -> StringValue:
        return self._make_request(
            url=self._server_path_prefix + RPC_PATH,
            ctx=ctx,
            request=request,
            response_obj=StringValue,
            **kwargs,
        )


class AsyncStubClient(AsyncTwirpClient):
    async def call(self, *, ctx: Context, request: Empty, **kwargs: Any) -> StringValue:
        return await self._make_request(
            url=self._server_path_prefix + RPC_PATH,
            ctx=ctx,
            request=request,
            response_obj=StringValue,
            **kwargs,
        )


Call = Callable[..., str]
"""`call(url, timeout=5)`: call the made-up RPC at `url`, and return the `value` of the
`StringValue` decoded from the reply"""


def call_sync(url: str, timeout: float = 5) -> str:
    """`Call` with the sync client (uses `requests`)"""
    client = StubClient(
        url,
        server_path_prefix="",
        session=requests.Session(),
        timeout=timeout,  # pyright: ignore[reportArgumentType]
    )
    return client.call(ctx=Context(), request=Empty()).value


def call_async(url: str, timeout: float = 5) -> str:
    """`Call` with the async client (uses `aiohttp`)"""

    async def go() -> str:
        async with aiohttp.ClientSession() as session:
            client = AsyncStubClient(
                url,
                server_path_prefix="",
                session=session,
                timeout=timeout,  # pyright: ignore[reportArgumentType]
            )
            res = await client.call(ctx=Context(), request=Empty())
            return res.value

    return asyncio.run(go())
