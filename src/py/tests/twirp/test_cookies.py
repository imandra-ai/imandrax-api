"""Not in Twirp (our choice): a client keeps the cookies the server sets, and sends them back

A load balancer can use a cookie to send all of a session's requests to the same server.
"""

from google.protobuf.wrappers_pb2 import StringValue
from stub_server import CallRpc, StubServer


def test_cookie_sent_back(server: StubServer, call: CallRpc) -> None:
    reply = StringValue(value="ok").SerializeToString()
    headers = {
        "Content-Type": "application/protobuf",
        "Set-Cookie": "affinity=abc; Path=/",
    }
    server.set_reply(200, reply, headers)
    # aiohttp's default cookie jar ignores cookies from an IP address, such as 127.0.0.1
    call(server.url.replace("127.0.0.1", "localhost"), times=2)
    assert [r.headers.get("cookie") for r in server.received] == [None, "affinity=abc"]
