"""Client errors and timeouts, against a local stand-in server

- The Twirp layer maps every failure to a `TwirpServerException` with the Twirp code and the HTTP
  status (spec 2.1): a Twirp JSON error by its `code`, a timeout to `deadline_exceeded`, a network
  failure to `unavailable`, an undecodable 200 reply to `internal`, and an intermediary's error
  status as in the Twirp spec. It does not follow redirects.
- `status` takes a timeout, like every other call.
- An invalid timeout is the caller's error, raised before any request (spec 4.6).
- The client's errors derive from `ImandraXError`.
"""
# ai-disclosure: ai-generated
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false

import asyncio
import json
import threading
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, cast

import aiohttp
import pytest
import requests

from imandrax_api import v1, v2
from imandrax_api.bindings import (
    session_pb2,
    simple_api_twirp,
    simple_api_twirp_async,
    utils_pb2,
)
from imandrax_api.twirp.errors import Errors
from imandrax_api.twirp.exceptions import TwirpServerException
from imandrax_api.v1._common import mk_context

Route = Callable[[], tuple[int, dict[str, str], bytes]]


class _Server(ThreadingHTTPServer):
    routes: dict[str, Route]
    """What to answer, by RPC method name"""
    hits: list[str]
    """The paths requested"""

    def handle_error(self, request: Any, client_address: Any) -> None:
        pass  # e.g. writing to a client that timed out


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        server = cast(_Server, self.server)
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        server.hits.append(self.path)
        status, headers, body = server.routes[self.path.rsplit("/", 1)[-1]]()
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        if "Content-Length" not in headers:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        pass


@pytest.fixture
def server() -> Iterator[_Server]:
    srv = _Server(("127.0.0.1", 0), _Handler)
    srv.routes = {}
    srv.hits = []
    t = threading.Thread(
        target=srv.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    t.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def url_of(srv: _Server) -> str:
    return f"http://127.0.0.1:{srv.server_address[1]}"


def ok(msg: Any, delay: float = 0) -> Route:
    def route() -> tuple[int, dict[str, str], bytes]:
        time.sleep(delay)
        return 200, {"Content-Type": "application/protobuf"}, msg.SerializeToString()

    return route


def twirp_error(status: int, code: str, msg: str) -> Route:
    body = json.dumps({"code": code, "msg": msg}).encode()
    return lambda: (status, {"Content-Type": "application/json"}, body)


def raw(status: int, body: bytes, headers: dict[str, str] | None = None) -> Route:
    return lambda: (status, headers or {}, body)


def status_rpc(url: str, is_async: bool, timeout: Any = 5) -> str:
    """Call the `status` RPC through the generated Twirp stubs"""
    if not is_async:
        client = simple_api_twirp.SimpleClient(
            url,
            timeout=timeout,
            server_path_prefix="/api/v1",
            session=requests.Session(),
        )
        return client.status(ctx=mk_context(), request=utils_pb2.Empty()).msg

    async def go() -> str:
        async with aiohttp.ClientSession() as session:
            client = simple_api_twirp_async.AsyncSimpleClient(
                url, timeout=timeout, server_path_prefix="/api/v1", session=session
            )
            return (
                await client.status(ctx=mk_context(), request=utils_pb2.Empty())
            ).msg

    return asyncio.run(go())


both = pytest.mark.parametrize("is_async", [False, True], ids=["sync", "async"])


# The Twirp layer (spec 2.1)
# ====================


@both
def test_ok(server: _Server, is_async: bool) -> None:
    server.routes["status"] = ok(utils_pb2.StringMsg(msg="fine"))
    assert status_rpc(url_of(server), is_async) == "fine"


@pytest.mark.xfail(
    strict=True,
    reason="not yet: the code is read from the HTTP status, so it is `unknown`",
)
@both
def test_twirp_json_error(server: _Server, is_async: bool) -> None:
    server.routes["status"] = twirp_error(404, "not_found", "no such thing")
    with pytest.raises(TwirpServerException) as e:
        status_rpc(url_of(server), is_async)
    assert e.value.code == Errors.NotFound
    assert e.value.message == "no such thing"
    assert e.value.meta["body"] == {"code": "not_found", "msg": "no such thing"}


@pytest.mark.xfail(
    strict=True,
    reason="not yet: the code is read from the HTTP status, and `Errors.DataLoss` is `data_loss`",
)
@both
def test_dataloss_code(server: _Server, is_async: bool) -> None:
    server.routes["status"] = twirp_error(500, "dataloss", "lost")
    with pytest.raises(TwirpServerException) as e:
        status_rpc(url_of(server), is_async)
    assert e.value.code == Errors.DataLoss


@both
def test_intermediary_error(server: _Server, is_async: bool) -> None:
    server.routes["status"] = raw(503, b"<html>Service Unavailable</html>")
    with pytest.raises(TwirpServerException) as e:
        status_rpc(url_of(server), is_async)
    assert e.value.code == Errors.Unavailable


@both
@pytest.mark.parametrize(
    ("route", "status"),
    [(twirp_error(404, "not_found", "no"), 404), (raw(503, b"down"), 503)],
    ids=["twirp", "intermediary"],
)
@pytest.mark.xfail(strict=True, reason="not yet: the error has no `status`")
def test_http_status(
    server: _Server, is_async: bool, route: Route, status: int
) -> None:
    """The error keeps the HTTP status of the reply"""
    server.routes["status"] = route
    with pytest.raises(TwirpServerException) as e:
        status_rpc(url_of(server), is_async)
    assert e.value.status == status


@pytest.mark.xfail(strict=True, reason="not yet: redirects are followed")
@both
def test_redirect_is_not_followed(server: _Server, is_async: bool) -> None:
    url = url_of(server)
    server.routes["status"] = raw(307, b"", {"Location": f"{url}/api/v1/x/status"})
    with pytest.raises(TwirpServerException) as e:
        status_rpc(url, is_async)
    assert e.value.code == Errors.Internal
    assert e.value.meta["location"] == f"{url}/api/v1/x/status"
    assert len(server.hits) == 1


@pytest.mark.xfail(strict=True, reason="not yet: a raw `DecodeError` escapes")
@both
def test_undecodable_reply(server: _Server, is_async: bool) -> None:
    server.routes["status"] = raw(200, b"\xff\xff\xff\xff")
    with pytest.raises(TwirpServerException) as e:
        status_rpc(url_of(server), is_async)
    assert e.value.code == Errors.Internal


@both
def test_timeout(server: _Server, is_async: bool) -> None:
    server.routes["status"] = ok(utils_pb2.StringMsg(msg="late"), delay=1)
    with pytest.raises(TwirpServerException) as e:
        status_rpc(url_of(server), is_async, timeout=0.1)
    assert e.value.code == Errors.DeadlineExceeded


@pytest.mark.parametrize(
    "is_async",
    [
        False,
        pytest.param(
            True,
            marks=pytest.mark.xfail(
                strict=True, reason="not yet: `ClientConnectorError` escapes"
            ),
        ),
    ],
    ids=["sync", "async"],
)
def test_connection_refused(is_async: bool) -> None:
    with pytest.raises(TwirpServerException) as e:
        status_rpc("http://127.0.0.1:1", is_async)
    assert e.value.code == Errors.Unavailable


@pytest.mark.xfail(
    strict=True,
    reason="not yet: `ChunkedEncodingError` and `ClientPayloadError` escape",
)
@both
def test_cut_off_body(server: _Server, is_async: bool) -> None:
    """A 200 reply whose body ends before its `Content-Length` is a network failure"""
    server.routes["status"] = raw(200, b"\x0a\x03ab", {"Content-Length": "100"})
    with pytest.raises(TwirpServerException) as e:
        status_rpc(url_of(server), is_async)
    assert e.value.code == Errors.Unavailable


# Clients
# ====================


def connect(cls: Any, url: str, status_timeout: Any = 0.1, **kwargs: Any) -> Any:
    """Connect a client of class `cls` and close it, returning what `status` gives"""
    if cls in (v1.Client, v2.Client):
        with cls(url=url, **kwargs) as c:
            return c.status(timeout=status_timeout)

    async def go() -> Any:
        async with cls(url=url, **kwargs) as c:
            return await c.status(timeout=status_timeout)

    return asyncio.run(go())


clients = pytest.mark.parametrize(
    "cls",
    [v1.Client, v1.AsyncClient, v2.Client, v2.AsyncClient],
    ids=["v1", "v1-async", "v2", "v2-async"],
)


def serve_session(server: _Server) -> None:
    server.routes["create_session"] = ok(session_pb2.Session(id="s"))
    server.routes["end_session"] = ok(utils_pb2.Empty())


invalid_timeouts = pytest.mark.parametrize(
    ("timeout", "error"),
    [(0, ValueError), (-1, ValueError), (float("nan"), ValueError), ("5", TypeError)],
    ids=["zero", "negative", "nan", "str"],
)


@clients
@invalid_timeouts
def test_invalid_call_timeout(
    server: _Server, cls: Any, timeout: Any, error: type[Exception]
) -> None:
    """An invalid timeout is the caller's error, raised before the request is sent (spec 4.6)"""
    serve_session(server)
    server.routes["status"] = ok(utils_pb2.StringMsg(msg="fine"))
    with pytest.raises(error, match="timeout"):
        connect(cls, url_of(server), status_timeout=timeout)
    assert not any(h.endswith("/status") for h in server.hits)


@clients
@invalid_timeouts
def test_invalid_client_timeout(
    server: _Server, cls: Any, timeout: Any, error: type[Exception]
) -> None:
    with pytest.raises(error, match="timeout"):
        connect(cls, url_of(server), timeout=timeout)
    assert server.hits == []


@clients
def test_status_timeout(server: _Server, cls: Any) -> None:
    """`status` takes a timeout, which overrides the client's"""
    serve_session(server)
    server.routes["status"] = ok(utils_pb2.StringMsg(msg="late"), delay=1)
    with pytest.raises(TwirpServerException) as e:
        connect(cls, url_of(server))
    assert e.value.code == Errors.DeadlineExceeded


@clients
def test_status(server: _Server, cls: Any) -> None:
    serve_session(server)
    server.routes["status"] = ok(utils_pb2.StringMsg(msg="fine"))
    res = connect(cls, url_of(server))
    assert (res if isinstance(res, str) else res.msg) == "fine"


def test_errors_derive_from_imandrax_error() -> None:
    for name in v2.errors.__all__:
        assert issubclass(getattr(v2, name), v2.ImandraXError), name
    assert v2.TwirpServerException is TwirpServerException
    assert v1.ClientClosedError is v2.ClientClosedError
    assert issubclass(v1.EndSessionError, v2.ImandraXError)
