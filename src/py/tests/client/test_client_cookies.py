"""The clients keep the cookies the server sets, and send them back (spec 2.1)

A load balancer can use a cookie to send all of a session's requests to the same server. The stub
server is at 127.0.0.1, so this also checks cookies from a server given by IP address.
"""

import asyncio
from collections.abc import Iterator

import pytest
from stub_server import StubServer, serve

from imandrax_api import v2


@pytest.fixture
def server() -> Iterator[StubServer]:
    with serve() as srv:
        # an empty protobuf body decodes as any message, so this answers every RPC
        srv.set_reply(
            200,
            b"",
            {
                "Content-Type": "application/protobuf",
                "Set-Cookie": "affinity=abc; Path=/",
            },
        )
        yield srv


def cookies_sent(server: StubServer) -> list[str | None]:
    return [r.headers.get("cookie") for r in server.received]


def test_sync(server: StubServer) -> None:
    with v2.Client(url=server.url, server_path_prefix="", session_id="s") as c:
        c.status()
    assert cookies_sent(server)[0] is None
    assert set(cookies_sent(server)[1:]) == {"affinity=abc"}


def test_async(server: StubServer) -> None:
    async def go() -> None:
        async with v2.AsyncClient(
            url=server.url, server_path_prefix="", session_id="s"
        ) as c:
            await c.status()

    asyncio.run(go())
    assert cookies_sent(server)[0] is None
    assert set(cookies_sent(server)[1:]) == {"affinity=abc"}
