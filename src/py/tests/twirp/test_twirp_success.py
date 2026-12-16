"""A 200 reply carries the response message, serialized as protobuf

Spec: https://twitchtv.github.io/twirp/docs/spec_v7.html
"""

from google.protobuf.wrappers_pb2 import StringValue
from stub_server import CallRpc, StubServer


def test_ok(server: StubServer, call: CallRpc) -> None:
    body = StringValue(value="fine").SerializeToString()
    server.set_reply(200, body, {"Content-Type": "application/protobuf"})
    assert call(server.url) == "fine"
