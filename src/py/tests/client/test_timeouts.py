"""The timeouts of the clients and of their calls, against a local stub server

- `status` takes a timeout, like every other call.
- An invalid timeout is the caller's error, raised before any request (spec 4.6).
- `timeout=None` means the default.
"""
# ai-disclosure: ai-generated

import asyncio
from collections.abc import Callable
from typing import Any

import pytest
from stub_server import StubServer

from imandrax_api import v1
from imandrax_api.bindings import utils_pb2
from imandrax_api.twirp.errors import Errors
from imandrax_api.twirp.exceptions import TwirpServerException

Connect = Callable[..., Any]

PROTOBUF = {"Content-Type": "application/protobuf"}

invalid_timeouts = pytest.mark.parametrize(
    ("timeout", "error"),
    [(0, ValueError), (-1, ValueError), (float("nan"), ValueError), ("5", TypeError)],
    ids=["zero", "negative", "nan", "str"],
)


@invalid_timeouts
def test_invalid_call_timeout(
    server: StubServer, connect: Connect, timeout: Any, error: type[Exception]
) -> None:
    """An invalid timeout is the caller's error, raised before the request is sent (spec 4.6)"""
    with pytest.raises(error, match="timeout"):
        connect(server.url, status_timeout=timeout)
    assert not any(r.path.endswith("/status") for r in server.received)


@invalid_timeouts
def test_invalid_client_timeout(
    server: StubServer, connect: Connect, timeout: Any, error: type[Exception]
) -> None:
    with pytest.raises(error, match="timeout"):
        connect(server.url, timeout=timeout)
    assert server.received == []


@pytest.mark.parametrize("cls", [v1.Client, v1.AsyncClient], ids=["v1", "v1-async"])
def test_client_timeout_none_is_the_default(server: StubServer, cls: Any) -> None:
    """`timeout=None` means the default, as in the methods, and not "no timeout" at all"""

    async def go() -> None:
        async with cls(url=server.url, timeout=None) as c:
            assert c._timeout == 30

    if cls is v1.AsyncClient:
        return asyncio.run(go())
    with cls(url=server.url, timeout=None) as c:
        assert c._timeout == 30


def test_status_timeout(server: StubServer, connect: Connect) -> None:
    """`status` takes a timeout, which overrides the client's"""
    server.set_reply(200, b"", PROTOBUF, delay=0.3, path="/status")
    with pytest.raises(TwirpServerException) as e:
        connect(server.url)
    assert e.value.code == Errors.DeadlineExceeded


def test_status(server: StubServer, connect: Connect) -> None:
    msg = utils_pb2.StringMsg(msg="fine").SerializeToString()
    server.set_reply(200, msg, PROTOBUF, path="/status")
    res = connect(server.url)
    assert (res if isinstance(res, str) else res.msg) == "fine"
