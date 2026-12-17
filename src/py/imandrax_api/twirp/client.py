from typing import Any

import requests
from google.protobuf.message import Message

from . import errors, exceptions
from .context import Context


class TwirpClient:
    def __init__(
        self,
        address: str,
        server_path_prefix: str,
        session: requests.Session | None = None,
        timeout: float = 5,
    ) -> None:
        self._address = address
        self._timeout = timeout
        # prefix used for RPCs
        self._server_path_prefix = server_path_prefix
        # use a session for cookie persistence and such; a new one per client if none is given
        self._session = session if session is not None else requests.Session()

    def _make_request(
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
        if "timeout" not in kwargs:
            kwargs["timeout"] = self._timeout
        headers = ctx.get_headers()
        if "headers" in kwargs:
            headers.update(kwargs["headers"])
        kwargs["headers"] = headers
        kwargs["headers"]["Content-Type"] = "application/protobuf"
        # don't follow redirects: a Twirp server never redirects, so a 3xx is reported as an error
        kwargs["allow_redirects"] = False
        try:
            resp = self._session.post(
                url=self._address + url, data=request.SerializeToString(), **kwargs
            )
            if resp.status_code == 200:
                return exceptions.decode_response(
                    resp.headers, resp.content, response_obj
                )
            raise exceptions.twirp_error_of_response(
                resp.status_code, resp.reason, resp.headers, resp.content
            )
        except requests.exceptions.Timeout as e:
            raise exceptions.TwirpServerException(
                code=errors.Errors.DeadlineExceeded,
                message=str(e),
            ) from e
        # a network failure: no connection, a dropped one, or a body cut short
        except (
            requests.exceptions.ConnectionError,
            requests.exceptions.ChunkedEncodingError,
        ) as e:
            raise exceptions.TwirpServerException(
                code=errors.Errors.Unavailable,
                message=str(e),
            ) from e
