"""Not in Twirp (our choice): the code when there is no usable reply"""

import pytest
from google.protobuf.wrappers_pb2 import StringValue
from stub_server import CallRpc, StubServer

from imandrax_api.twirp.exceptions import TwirpServerException

PROTOBUF = {"Content-Type": "application/protobuf"}


def error_of(call: CallRpc, url: str, timeout: float = 5) -> TwirpServerException:
    with pytest.raises(TwirpServerException) as e:
        call(url, timeout=timeout)
    return e.value


def code_of(call: CallRpc, url: str, timeout: float = 5) -> str:
    return error_of(call, url, timeout).code


def test_undecodable_200(server: StubServer, call: CallRpc) -> None:
    """A 200 whose body is not the response message"""
    server.set_reply(200, b"\xff\xff\xff\xff", PROTOBUF)
    assert code_of(call, server.url) == "internal"


@pytest.mark.parametrize("content_type", ["text/html", "application/json", None])
def test_200_not_protobuf(
    server: StubServer, call: CallRpc, content_type: str | None
) -> None:
    """A 200 that is not protobuf, e.g. a proxy's page, even if its body decodes"""
    headers = {"Content-Type": content_type} if content_type else {}
    server.set_reply(200, StringValue(value="fine").SerializeToString(), headers)
    assert code_of(call, server.url) == "internal"


def test_timeout(server: StubServer, call: CallRpc) -> None:
    server.set_reply(200, StringValue(value="late").SerializeToString(), delay=1)
    assert code_of(call, server.url, timeout=0.1) == "deadline_exceeded"


def test_cut_off_body(server: StubServer, call: CallRpc) -> None:
    """A 200 whose body ends before its `Content-Length`: the connection broke"""
    body = StringValue(value="fine").SerializeToString()
    server.set_reply(200, body, PROTOBUF | {"Content-Length": str(len(body) + 100)})
    assert code_of(call, server.url) == "unavailable"


def test_connection_refused(call: CallRpc) -> None:
    assert code_of(call, "http://127.0.0.1:1") == "unavailable"


def test_cause(call: CallRpc) -> None:
    """The HTTP library's exception is the cause, and not in `meta`"""
    e = error_of(call, "http://127.0.0.1:1")
    assert e.__cause__ is not None
    assert e.meta == {}
