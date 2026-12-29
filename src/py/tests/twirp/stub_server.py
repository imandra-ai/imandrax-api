"""A stub HTTP server, and a client shaped like a generated Twirp client to call it

- `StubServer`:
    - a plain HTTP server with no Twirp service or RPCs.
    - answers every POST, whatever its path or body, with the reply its last `set_reply(...)` gave,
    - unless `set_reply(..., path=...)` gave that path a reply of its own, and
    - records the request in `received`.
- Client helpers:
    - `StubClient` and `AsyncStubClient` have one made-up RPC `call`, built the way
generated clients build theirs: on `TwirpClient._make_request` (or the async one).
    - They do not depend on any actual RPCs or messages, only protobuf's built-in
`StringValue` (out) and, unless a test gives another request, `Empty` (in).
"""

import asyncio
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, NamedTuple, Protocol

import aiohttp
from google.protobuf.empty_pb2 import Empty
from google.protobuf.message import Message
from google.protobuf.wrappers_pb2 import StringValue

from imandrax_api.twirp.async_client import AsyncTwirpClient
from imandrax_api.twirp.client import TwirpClient
from imandrax_api.twirp.context import Context


class Request(NamedTuple):
    """A request the stub server got"""

    path: str
    headers: dict[str, str]
    """With lowercase names"""
    body: bytes


Reply = tuple[int, bytes, dict[str, str], float]


class StubServer(ThreadingHTTPServer):
    """Answers every POST with a canned reply, whatever its body: the reply for its path if one was
    set, else the reply for every path; records each request"""

    daemon_threads = True
    reply: Reply
    path_replies: dict[str, Reply]
    """The replies for the paths that end with the key"""
    received: list[Request]
    """The requests it got, in order"""

    def set_reply(
        self,
        status: int,
        body: bytes = b"",
        headers: dict[str, str] | None = None,
        delay: float = 0,
        path: str | None = None,
    ) -> None:
        """Send this reply to every request from now on, after `delay` seconds

        With `path`, send it only to the requests whose path ends with `path`; they get it whatever
        the reply for every request is.

        `Content-Length` is the body's length, unless `headers` gives one.
        """
        reply = (status, body, headers or {}, delay)
        if path is None:
            self.reply = reply
        else:
            self.path_replies[path] = reply

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        assert isinstance(self.server, StubServer)
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        headers = {k.lower(): v for k, v in self.headers.items()}
        self.server.received.append(Request(self.path, headers, body))
        for_path = (
            r for p, r in self.server.path_replies.items() if self.path.endswith(p)
        )
        status, body, headers, delay = next(for_path, None) or self.server.reply
        time.sleep(delay)
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        if "content-length" not in (k.lower() for k in headers):
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


@contextmanager
def serve() -> Generator[StubServer]:
    """A `StubServer` on a free local port, running until the context manager (`with` block) ends"""
    srv = StubServer(("127.0.0.1", 0), _Handler)
    srv.received = []
    srv.path_replies = {}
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
    def call(self, *, ctx: Context, request: Message, **kwargs: Any) -> StringValue:
        return self._make_request(
            url=self._server_path_prefix + RPC_PATH,
            ctx=ctx,
            request=request,
            response_obj=StringValue,
            **kwargs,
        )


class AsyncStubClient(AsyncTwirpClient):
    async def call(
        self, *, ctx: Context, request: Message, **kwargs: Any
    ) -> StringValue:
        return await self._make_request(
            url=self._server_path_prefix + RPC_PATH,
            ctx=ctx,
            request=request,
            response_obj=StringValue,
            **kwargs,
        )


class CallRpc(Protocol):
    """Call the made-up RPC at `url` with `request` (`Empty()` by default) and `ctx` (a fresh
    `Context()` by default), and return the `value` of the `StringValue` decoded from the reply

    With `times`, call it that many times through the same client, and return the last value.
    """

    def __call__(
        self,
        url: str,
        timeout: float = 5,
        request: Message | None = None,
        ctx: Context | None = None,
        times: int = 1,
    ) -> str: ...


def call_sync(
    url: str,
    timeout: float = 5,
    request: Message | None = None,
    ctx: Context | None = None,
    times: int = 1,
) -> str:
    """`CallRpc` with the sync client (uses `requests`), on the session it makes itself"""
    client = StubClient(url, server_path_prefix="", timeout=timeout)
    values = [
        client.call(ctx=ctx or Context(), request=request or Empty()).value
        for _ in range(times)
    ]
    return values[-1]


def call_async(
    url: str,
    timeout: float = 5,
    request: Message | None = None,
    ctx: Context | None = None,
    times: int = 1,
) -> str:
    """`CallRpc` with the async client (uses `aiohttp`)"""

    async def go() -> str:
        async with aiohttp.ClientSession() as session:
            client = AsyncStubClient(
                url, server_path_prefix="", session=session, timeout=timeout
            )
            values = [
                (
                    await client.call(ctx=ctx or Context(), request=request or Empty())
                ).value
                for _ in range(times)
            ]
            return values[-1]

    return asyncio.run(go())
