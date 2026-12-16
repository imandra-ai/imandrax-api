"""Not in Twirp (our choice): `TwirpServerException.status` is the reply's HTTP status

It is `None` when there was no reply.
"""
# `status` is not on TwirpServerException yet
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false

import json

import pytest
from stub_server import Call, StubServer

from imandrax_api.twirp.exceptions import TwirpServerException


def status_of(call: Call, url: str) -> int | None:
    with pytest.raises(TwirpServerException) as e:
        call(url)
    return e.value.status


def test_twirp_error(server: StubServer, call: Call) -> None:
    body = json.dumps({"code": "not_found", "msg": ""}).encode()
    server.answer(404, body, {"Content-Type": "application/json"})
    assert status_of(call, server.url) == 404


def test_intermediary(server: StubServer, call: Call) -> None:
    server.answer(502, b"<html>Bad Gateway</html>", {"Content-Type": "text/html"})
    assert status_of(call, server.url) == 502


def test_undecodable_200(server: StubServer, call: Call) -> None:
    server.answer(200, b"\xff\xff\xff\xff")
    assert status_of(call, server.url) == 200


def test_no_reply(call: Call) -> None:
    assert status_of(call, "http://127.0.0.1:1") is None
