"""Fixtures: `server`, a fresh stub server; `call`, run once with each client (sync, async)"""

from collections.abc import Iterator

import pytest
from stub_server import Call, StubServer, call_async, call_sync, serve


@pytest.fixture
def server() -> Iterator[StubServer]:
    with serve() as srv:
        yield srv


@pytest.fixture(params=["sync", "async"])
def call(request: pytest.FixtureRequest) -> Call:
    return call_sync if request.param == "sync" else call_async
