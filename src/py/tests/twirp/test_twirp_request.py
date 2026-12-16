"""A request: an HTTP POST to the RPC's URL, with the request message as the body

Our client sends binary protobuf, so `Content-Type: application/protobuf`; the spec also allows
`application/json`.
Spec, "Overview" > "URLs" and "Requests": https://twitchtv.github.io/twirp/docs/spec_v7.html
"""

from google.protobuf.wrappers_pb2 import StringValue
from stub_server import RPC_PATH, CallRpc, StubServer


def test_request(server: StubServer, call: CallRpc) -> None:
    """The stub only handles POST, so any request it records was a POST"""
    reply = StringValue(value="ok").SerializeToString()
    server.set_reply(200, reply, {"Content-Type": "application/protobuf"})
    request = StringValue(value="hello")
    call(server.url, request=request)
    [req] = server.received
    assert req.path == RPC_PATH
    assert req.headers["content-type"] == "application/protobuf"
    assert req.body == request.SerializeToString()
