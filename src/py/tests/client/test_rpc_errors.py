"""Client errors and timeouts, against a local stand-in server

- A session request rejected for its API version raises `ApiVersionMismatchError` (spec 4.2).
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

import pytest

from imandrax_api import v1, v2
from imandrax_api.bindings import (
    session_pb2,
    utils_pb2,
)
from imandrax_api.twirp.errors import Errors
from imandrax_api.twirp.exceptions import TwirpServerException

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


@clients
def test_version_mismatch_on_create(server: _Server, cls: Any) -> None:
    server.routes["create_session"] = twirp_error(
        400, "invalid_argument", "bad version"
    )
    with pytest.raises(v2.ApiVersionMismatchError, match="upgrading") as e:
        connect(cls, url_of(server))
    assert isinstance(e.value, v2.ImandraXError)
    assert isinstance(e.value.__cause__, TwirpServerException)


@clients
def test_version_mismatch_on_open(server: _Server, cls: Any) -> None:
    server.routes["open_session"] = twirp_error(400, "invalid_argument", "bad version")
    with pytest.raises(v2.ApiVersionMismatchError):
        connect(cls, url_of(server), session_id="s")


@clients
@pytest.mark.parametrize(
    "kwargs",
    [{}, {"session_id": "s"}, {"session_id": "s", "create_if_not_found": True}],
    ids=["create", "open", "open-or-create"],
)
def test_version_mismatch_from_gateway(
    server: _Server, cls: Any, kwargs: dict[str, Any]
) -> None:
    """The deployed gateway answers an API version it has no server for with a bare 404"""
    for method in ("create_session", "open_session"):
        server.routes[method] = raw(404, b"fault filter abort")
    with pytest.raises(v2.ApiVersionMismatchError, match="check the URL") as e:
        connect(cls, url_of(server), **kwargs)
    assert isinstance(e.value.__cause__, TwirpServerException)
    assert e.value.__cause__.code == Errors.BadRoute


@clients
def test_gateway_404_elsewhere_is_not_a_mismatch(server: _Server, cls: Any) -> None:
    serve_session(server)
    server.routes["status"] = raw(404, b"fault filter abort")
    with pytest.raises(TwirpServerException) as e:
        connect(cls, url_of(server))
    assert e.value.code == Errors.BadRoute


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


@pytest.mark.parametrize("cls", [v1.Client, v1.AsyncClient], ids=["v1", "v1-async"])
def test_client_timeout_none_is_the_default(server: _Server, cls: Any) -> None:
    """`timeout=None` means the default, as in the methods, and not "no timeout" at all"""
    serve_session(server)

    async def go() -> None:
        async with cls(url=url_of(server), timeout=None) as c:
            assert c._timeout == 30

    if cls is v1.AsyncClient:
        return asyncio.run(go())
    with cls(url=url_of(server), timeout=None) as c:
        assert c._timeout == 30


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
