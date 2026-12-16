"""A stub Twirp server, and the generated Twirp client that calls it

- `StubServer` answers every request as its last `answer(...)` says, whatever the request.
- `call_sync` and `call_async` call the `status` RPC, which returns a `StringMsg`.
"""
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false

import asyncio
import threading
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import aiohttp
import requests

from imandrax_api.bindings import simple_api_twirp, simple_api_twirp_async, utils_pb2
from imandrax_api.twirp.context import Context


class StubServer(ThreadingHTTPServer):
    daemon_threads = True
    reply: tuple[int, bytes, dict[str, str], float]
    hits: int = 0
    """How many requests it got"""

    def answer(
        self,
        status: int,
        body: bytes = b"",
        headers: dict[str, str] | None = None,
        delay: float = 0,
    ) -> None:
        """Answer every request with this reply, after `delay` seconds"""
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


Call = Callable[..., str]
"""`call(url, timeout=5)`: the `msg` of the `status` RPC's reply"""


def call_sync(url: str, timeout: float = 5) -> str:
    client = simple_api_twirp.SimpleClient(
        url,
        server_path_prefix="",
        session=requests.Session(),
        timeout=timeout,  # pyright: ignore[reportArgumentType]
    )
    return client.status(ctx=Context(), request=utils_pb2.Empty()).msg


def call_async(url: str, timeout: float = 5) -> str:
    async def go() -> str:
        async with aiohttp.ClientSession() as session:
            client = simple_api_twirp_async.AsyncSimpleClient(
                url,
                server_path_prefix="",
                session=session,
                timeout=timeout,  # pyright: ignore[reportArgumentType]
            )
            res = await client.status(ctx=Context(), request=utils_pb2.Empty())
            return res.msg

    return asyncio.run(go())
