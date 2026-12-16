"""Not in Twirp (our choice): the headers set on the `Context` are sent with the request"""

from google.protobuf.wrappers_pb2 import StringValue
from stub_server import CallRpc, StubServer

from imandrax_api.twirp.context import Context


def test_context_headers(server: StubServer, call: CallRpc) -> None:
    reply = StringValue(value="ok").SerializeToString()
    server.set_reply(200, reply, {"Content-Type": "application/protobuf"})
    ctx = Context(headers={"Authorization": "Bearer k", "X-Api-Version": "1"})
    call(server.url, ctx=ctx)
    [req] = server.received
    assert req.headers["authorization"] == "Bearer k"
    assert req.headers["x-api-version"] == "1"
