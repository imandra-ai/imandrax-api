"""Fixtures shared by the client tests

For the tests that talk to an ImandraX server: `url` and `api_key`. The server is, by precedence:
- `IMANDRAX_URL`, if set
- the deployment `IMANDRAX_DEPLOYMENT` names: `dev` or `prod`
- prod

For the tests that talk to a local stub server instead: `server` and `connect`.
"""

import asyncio
import os
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from stub_server import StubServer, serve

import imandrax_api
from imandrax_api import v1, v2

_DEPLOYMENTS = {"dev": imandrax_api.url_dev, "prod": imandrax_api.url_prod}


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """mark every test that (transitively) needs the API key as `network`."""
    for item in items:
        if "api_key" in getattr(item, "fixturenames", ()):
            item.add_marker(pytest.mark.network)


@pytest.fixture(scope="session")
def url() -> str:
    if url := os.environ.get("IMANDRAX_URL"):
        return url
    deployment = os.environ.get("IMANDRAX_DEPLOYMENT") or "prod"
    if deployment not in _DEPLOYMENTS:
        raise pytest.UsageError(
            f"IMANDRAX_DEPLOYMENT={deployment!r}, expected one of {sorted(_DEPLOYMENTS)}"
        )
    return _DEPLOYMENTS[deployment]


@pytest.fixture(scope="session")
def api_key() -> str | None:
    return os.environ.get("IMANDRAX_API_KEY") or os.environ.get("IMANDRA_UNI_KEY")


@pytest.fixture
def server() -> Iterator[StubServer]:
    """A stub server that answers every RPC with an empty message, until told otherwise"""
    with serve() as srv:
        # an empty protobuf body decodes as any message
        srv.set_reply(200, b"", {"Content-Type": "application/protobuf"})
        yield srv


@pytest.fixture(
    params=[v1.Client, v1.AsyncClient, v2.Client, v2.AsyncClient],
    ids=["v1", "v1-async", "v2", "v2-async"],
)
def connect(request: pytest.FixtureRequest) -> Callable[..., Any]:
    """`connect(url, status_timeout=0.1, **kwargs)`: connect a client made with `kwargs`, call
    `status` and close it, returning what `status` gave. Run once with each client class."""
    cls: Any = request.param

    def connect(url: str, status_timeout: Any = 0.1, **kwargs: Any) -> Any:
        if cls in (v1.Client, v2.Client):
            with cls(url=url, **kwargs) as c:
                return c.status(timeout=status_timeout)

        async def go() -> Any:
            async with cls(url=url, **kwargs) as c:
                return await c.status(timeout=status_timeout)

        return asyncio.run(go())

    return connect
