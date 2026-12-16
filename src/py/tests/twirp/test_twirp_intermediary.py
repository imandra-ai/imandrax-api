"""A non-200 reply that is not a Twirp error, e.g. from a proxy or load balancer in between

The Twirp code is derived from the HTTP status, and `meta` records the original reply.
Errors guide, "HTTP Errors from Intermediary Proxies":
https://twitchtv.github.io/twirp/docs/errors.html#http-errors-from-intermediary-proxies
"""
# `meta` is untyped
# pyright: reportUnknownMemberType=false

import pytest
from stub_server import CallRpc, StubServer

from imandrax_api.twirp.exceptions import TwirpServerException

GUIDE_CODES = {
    400: "internal",
    401: "unauthenticated",
    403: "permission_denied",
    404: "bad_route",
    429: "resource_exhausted",
    502: "unavailable",
    503: "unavailable",
    504: "unavailable",
    500: "unknown",
    418: "unknown",
}
"""The Twirp code for each HTTP status, as the guide lists them; any other status is `unknown`"""

BODIES = {
    "html": (b"<html>Bad Gateway</html>", "text/html"),
    "text": (b"upstream connect error", "text/plain"),
    "json": (b'{"message": "upstream error"}', "application/json"),
}


@pytest.mark.parametrize("kind", BODIES)
@pytest.mark.parametrize(("status", "code"), GUIDE_CODES.items())
def test_code_from_status(
    server: StubServer, call: CallRpc, status: int, code: str, kind: str
) -> None:
    body, content_type = BODIES[kind]
    server.set_reply(status, body, {"Content-Type": content_type})
    with pytest.raises(TwirpServerException) as e:
        call(server.url)
    assert e.value.code == code
    assert e.value.meta["http_error_from_intermediary"] == "true"
    assert e.value.meta["status_code"] == str(status)
    assert e.value.meta["body"] == body.decode()


def test_redirect(server: StubServer, call: CallRpc) -> None:
    """A 3xx is `internal`, with the `Location` in `meta`

    To see the 3xx at all, the client must not follow it: Twirp uses POST, which should not
    redirect.
    """
    location = f"{server.url}/elsewhere"
    server.set_reply(307, headers={"Location": location})
    with pytest.raises(TwirpServerException) as e:
        call(server.url)
    assert e.value.code == "internal"
    assert e.value.meta["location"] == location
    assert len(server.received) == 1
