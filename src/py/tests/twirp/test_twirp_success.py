"""A 200 reply carries the response message, serialized as protobuf

Spec: https://twitchtv.github.io/twirp/docs/spec_v7.html
"""

from stub_server import Call, StubServer

from imandrax_api.bindings import utils_pb2


def test_ok(server: StubServer, call: Call) -> None:
    body = utils_pb2.StringMsg(msg="fine").SerializeToString()
    server.answer(200, body, {"Content-Type": "application/protobuf"})
    assert call(server.url) == "fine"
