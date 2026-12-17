from typing import Any

import aiohttp  # type: ignore[import-not-found]
from google.protobuf.message import Message

from . import errors, exceptions
from .context import Context


class AsyncTwirpClient:
    def __init__(
        self,
        address: str,
        server_path_prefix: str,
        session: aiohttp.ClientSession,
        timeout: float = 5,
    ) -> None:
        self._address = address
        self._session = session
        # prefix used for RPCs
        self._server_path_prefix = server_path_prefix
        self._timeout: aiohttp.ClientTimeout = aiohttp.ClientTimeout(total=timeout)

    async def _make_request(
        self,
        *,
        url: str,
        ctx: Context,
        request: Message,
        response_obj: type[Message],
        **kwargs: Any,
    ) -> Any:
        # `Any`, not the type of `response_obj`: generated clients get that from the protobuf
        # symbol database, where it is only `type[Message]`
        headers = ctx.get_headers()
        if "timeout" not in kwargs:
            kwargs["timeout"] = self._timeout
        if "headers" in kwargs:
            headers.update(kwargs["headers"])
        kwargs["headers"] = headers
        kwargs["headers"]["Content-Type"] = "application/protobuf"
        # don't follow redirects: a Twirp server never redirects, so a 3xx is reported as an error
        kwargs["allow_redirects"] = False

        try:
            async with await self._session.post(
                url=self._address + url, data=request.SerializeToString(), **kwargs
            ) as resp:
                if resp.status == 200:
                    return exceptions.decode_response(
                        resp.headers, await resp.read(), response_obj
                    )
                raise exceptions.twirp_error_of_response(
                    resp.status, resp.reason, resp.headers, await resp.read()
                )
        except TimeoutError as e:
            raise exceptions.TwirpServerException(
                code=errors.Errors.DeadlineExceeded,
                message=str(e) or "request timeout",
            ) from e
        # a network failure: no connection, a dropped one, or a body cut short
        except (aiohttp.ClientConnectionError, aiohttp.ClientPayloadError) as e:
            raise exceptions.TwirpServerException(
                code=errors.Errors.Unavailable,
                message=str(e),
            ) from e
