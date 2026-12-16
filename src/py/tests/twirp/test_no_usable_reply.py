"""Not in Twirp (our choice): the code when there is no usable reply"""

import pytest
from stub_server import Call, StubServer

from imandrax_api.bindings import utils_pb2
from imandrax_api.twirp.exceptions import TwirpServerException


def code_of(call: Call, url: str, timeout: float = 5) -> str:
    with pytest.raises(TwirpServerException) as e:
        call(url, timeout=timeout)
    return e.value.code


def test_undecodable_200(server: StubServer, call: Call) -> None:
    """A 200 whose body is not the response message"""
    server.answer(200, b"\xff\xff\xff\xff")
    assert code_of(call, server.url) == "internal"


def test_timeout(server: StubServer, call: Call) -> None:
    server.answer(200, utils_pb2.StringMsg(msg="late").SerializeToString(), delay=1)
    assert code_of(call, server.url, timeout=0.1) == "deadline_exceeded"


def test_connection_refused(call: Call) -> None:
    assert code_of(call, "http://127.0.0.1:1") == "unavailable"
