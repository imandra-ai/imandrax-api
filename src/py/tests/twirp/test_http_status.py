"""`TwirpServerException.status` is the HTTP status of the reply as received"""

import json

import pytest
from stub_server import CallRpc, StubServer

from imandrax_api.twirp.exceptions import TwirpServerException


def status_of(call: CallRpc, url: str, timeout: float = 5) -> int | None:
    with pytest.raises(TwirpServerException) as e:
        call(url, timeout=timeout)
    return e.value.status


def test_twirp_error(server: StubServer, call: CallRpc) -> None:
    body = json.dumps({"code": "not_found", "msg": ""}).encode()
    server.set_reply(404, body, {"Content-Type": "application/json"})
    assert status_of(call, server.url) == 404


def test_intermediary(server: StubServer, call: CallRpc) -> None:
    """The status received, not the one of the code (`unavailable` is 503)"""
    server.set_reply(502, b"<html>Bad Gateway</html>", {"Content-Type": "text/html"})
    assert status_of(call, server.url) == 502


def test_redirect(server: StubServer, call: CallRpc) -> None:
    server.set_reply(307, headers={"Location": server.url + "/elsewhere"})
    assert status_of(call, server.url) == 307


def test_undecodable_200(server: StubServer, call: CallRpc) -> None:
    server.set_reply(200, b"\xff\xff\xff\xff", {"Content-Type": "application/protobuf"})
    assert status_of(call, server.url) == 200


def test_200_not_protobuf(server: StubServer, call: CallRpc) -> None:
    server.set_reply(200, b"<html>hi</html>", {"Content-Type": "text/html"})
    assert status_of(call, server.url) == 200


def test_timeout(server: StubServer, call: CallRpc) -> None:
    server.set_reply(200, delay=1)
    assert status_of(call, server.url, timeout=0.1) is None


def test_connection_refused(call: CallRpc) -> None:
    assert status_of(call, "http://127.0.0.1:1") is None
