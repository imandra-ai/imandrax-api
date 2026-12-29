"""The stub server sends the reply it was told to, to any request, and records the request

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
    assert [r.path for r in server.received] == ["/", "/any/rpc"]


def test_set_reply_for_a_path(server: StubServer) -> None:
    server.set_reply(200)
    server.set_reply(404, path="/status")
    for path, status in [("/rpc/status", 404), ("/rpc/other", 200)]:
        assert requests.post(server.url + path).status_code == status


def test_received(server: StubServer) -> None:
    server.set_reply(200)
    requests.post(server.url + "/a/b", data=b"payload", headers={"X-Thing": "1"})
    [req] = server.received
    assert req.path == "/a/b"
    assert req.headers["x-thing"] == "1"
    assert req.body == b"payload"
