"""A session request rejected for its API version raises `ApiVersionMismatchError` (spec 4.2)

Checked against a local stub server.
"""
# ai-disclosure: ai-generated

import json
from collections.abc import Callable
from typing import Any

import pytest
from stub_server import StubServer

from imandrax_api import v2
from imandrax_api.twirp.errors import Errors
from imandrax_api.twirp.exceptions import TwirpServerException

Connect = Callable[..., Any]


def reject_version(server: StubServer) -> None:
    """Answer every request the way a server that rejects the API version does"""
    server.set_reply(
        400,
        json.dumps({"code": "invalid_argument", "msg": "bad version"}).encode(),
        {"Content-Type": "application/json"},
    )


def test_version_mismatch_on_create(server: StubServer, connect: Connect) -> None:
    reject_version(server)
    with pytest.raises(v2.ApiVersionMismatchError, match="upgrading") as e:
        connect(server.url)
    assert isinstance(e.value, v2.ImandraXError)
    assert isinstance(e.value.__cause__, TwirpServerException)


def test_version_mismatch_on_open(server: StubServer, connect: Connect) -> None:
    reject_version(server)
    with pytest.raises(v2.ApiVersionMismatchError):
        connect(server.url, session_id="s")


@pytest.mark.parametrize(
    "kwargs",
    [{}, {"session_id": "s"}, {"session_id": "s", "create_if_not_found": True}],
    ids=["create", "open", "open-or-create"],
)
def test_version_mismatch_from_gateway(
    server: StubServer, connect: Connect, kwargs: dict[str, Any]
) -> None:
    """The deployed gateway answers an API version it has no server for with a bare 404"""
    server.set_reply(404, b"fault filter abort")
    with pytest.raises(v2.ApiVersionMismatchError, match="check the URL") as e:
        connect(server.url, **kwargs)
    assert isinstance(e.value.__cause__, TwirpServerException)
    assert e.value.__cause__.code == Errors.BadRoute


def test_gateway_404_elsewhere_is_not_a_mismatch(
    server: StubServer, connect: Connect
) -> None:
    server.set_reply(404, b"fault filter abort", path="/status")
    with pytest.raises(TwirpServerException) as e:
        connect(server.url)
    assert e.value.code == Errors.BadRoute
