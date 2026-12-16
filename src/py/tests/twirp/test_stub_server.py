"""The stub server sends the reply it was told to, to any request

Checked with plain `requests`, so a failure in the other tests is the client's, not the stub's.
"""

import requests
from stub_server import StubServer


def test_set_reply(server: StubServer) -> None:
    server.set_reply(
        status=418,
        body=b"short and stout",
        headers={"X-Teapot": "yes"},
    )
    for path in ["/", "/any/rpc"]:
        resp = requests.post(server.url + path, data=b"ignored", allow_redirects=False)
        assert resp.status_code == 418
        assert resp.headers["X-Teapot"] == "yes"
        assert resp.content == b"short and stout"
    assert server.hits == 2
