"""A Twirp error: a JSON body `{"code": ..., "msg": ..., "meta": {...}}` and the code's status

Spec, "Errors": https://twitchtv.github.io/twirp/docs/spec_v7.html#errors
"""
# `meta` is untyped
# pyright: reportUnknownMemberType=false

import json
from typing import Any

import pytest
from stub_server import CallRpc, StubServer

from imandrax_api.twirp.exceptions import TwirpServerException

SPEC_CODES = {
    "canceled": 408,
    "unknown": 500,
    "invalid_argument": 400,
    "malformed": 400,
    "deadline_exceeded": 408,
    "not_found": 404,
    "bad_route": 404,
    "already_exists": 409,
    "permission_denied": 403,
    "unauthenticated": 401,
    "resource_exhausted": 429,
    "failed_precondition": 412,
    "aborted": 409,
    "out_of_range": 400,
    "unimplemented": 501,
    "internal": 500,
    "unavailable": 503,
    "dataloss": 500,
}
"""Every Twirp error code and its HTTP status, copied from the spec"""


def error_of(server: StubServer, call: CallRpc, status: int, err: dict[str, Any]):
    """The exception for a Twirp error `err` sent with HTTP status `status`"""
    server.set_reply(
        status, json.dumps(err).encode(), {"Content-Type": "application/json"}
    )
    with pytest.raises(TwirpServerException) as e:
        call(server.url)
    return e.value


@pytest.mark.parametrize(("code", "status"), SPEC_CODES.items())
def test_code_and_msg(
    server: StubServer, call: CallRpc, code: str, status: int
) -> None:
    e = error_of(server, call, status, {"code": code, "msg": "what went wrong"})
    assert e.code == code
    assert e.message == "what went wrong"


def test_meta(server: StubServer, call: CallRpc) -> None:
    meta = {"target": "Balrog", "power": "999"}
    e = error_of(
        server, call, 403, {"code": "permission_denied", "msg": "", "meta": meta}
    )
    assert e.meta == meta


def test_no_meta(server: StubServer, call: CallRpc) -> None:
    """`meta` is optional; without one, there is no metadata"""
    e = error_of(server, call, 404, {"code": "not_found", "msg": ""})
    assert e.meta == {}
