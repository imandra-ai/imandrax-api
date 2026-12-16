"""Not in Twirp (our choice): the code when there is no usable reply"""

import pytest
from google.protobuf.wrappers_pb2 import StringValue
from stub_server import CallRpc, StubServer

from imandrax_api.twirp.exceptions import TwirpServerException


def code_of(call: CallRpc, url: str, timeout: float = 5) -> str:
    with pytest.raises(TwirpServerException) as e:
        call(url, timeout=timeout)
    return e.value.code


def test_undecodable_200(server: StubServer, call: CallRpc) -> None:
    """A 200 whose body is not the response message"""
    server.set_reply(200, b"\xff\xff\xff\xff")
    assert code_of(call, server.url) == "internal"


def test_timeout(server: StubServer, call: CallRpc) -> None:
    server.set_reply(200, StringValue(value="late").SerializeToString(), delay=1)
    assert code_of(call, server.url, timeout=0.1) == "deadline_exceeded"


def test_connection_refused(call: CallRpc) -> None:
    assert code_of(call, "http://127.0.0.1:1") == "unavailable"
