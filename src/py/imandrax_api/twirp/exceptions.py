from __future__ import annotations

import json
from collections.abc import Mapping
from http.client import HTTPException
from typing import Any, cast

from google.protobuf.message import DecodeError, Message

from .._errors import ImandraXError
from . import errors


class TwirpServerException(ImandraXError, HTTPException):
    """A failed Twirp RPC call, with or without a reply (e.g. a timeout)

    Attributes:
        code: Twirp error code.
        message: Error message.
        meta: Extra details.
        status: HTTP status of the reply, `None` if none.
    """

    def __init__(
        self,
        *,
        code: str,
        message: str,
        meta: Mapping[str, str] | None = None,
        status: int | None = None,
    ) -> None:
        try:
            self._code = errors.Errors(code)
        except ValueError:
            self._code = errors.Errors.Unknown
        self._message = message
        self._meta = dict(meta or {})
        self._status = status
        super().__init__(message, self._meta)

    @property
    def code(self) -> errors.Errors:
        return self._code

    @property
    def message(self) -> str:
        return self._message

    @property
    def meta(self) -> dict[str, str]:
        return self._meta

    @property
    def status(self) -> int | None:
        """The HTTP status of the reply, `None` when there was no reply"""
        return self._status

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self._code.value,
            "msg": self._message,
            "meta": dict(self._meta),
        }

    def to_json_bytes(self) -> bytes:
        return json.dumps(self.to_dict()).encode("utf-8")

    @staticmethod
    def from_json(err_dict: Mapping[str, Any]) -> TwirpServerException:
        return TwirpServerException(
            code=err_dict.get("code", errors.Errors.Unknown),
            message=err_dict.get("msg", ""),
            meta=err_dict.get("meta", {}),
        )


def InvalidArgument(*, argument: str, error: str) -> TwirpServerException:
    return TwirpServerException(
        code=errors.Errors.InvalidArgument,
        message=f"{argument} {error}",
        meta={"argument": argument},
    )


def RequiredArgument(*, argument: str) -> TwirpServerException:
    return InvalidArgument(argument=argument, error="is required")


def twirp_error_from_intermediary(
    status: int, reason: str | None, headers: Mapping[str, str], body: str
) -> TwirpServerException:
    """Build the exception for an HTTP reply that is not a Twirp error, e.g. from a proxy.

    The Twirp code is derived from the HTTP status, and `meta` records the original reply, as in
    https://twitchtv.github.io/twirp/docs/errors.html#http-errors-from-intermediary-proxies.

    Args:
        status: HTTP status code.
        reason: HTTP reason phrase, if any.
        headers: Reply headers; only `Location` is read.
        body: Reply body, decoded.

    Returns:
        `internal` for a redirect (3xx), else the guide's code for `status`.
    """
    meta: dict[str, str] = {
        "http_error_from_intermediary": "true",
        "status_code": str(status),
    }

    if 300 <= status < 400:
        # twirp uses POST which should not redirect
        code = errors.Errors.Internal
        location = headers.get("location", "")
        message = f'unexpected HTTP status code {status} "{reason}" received, Location="{location}"'
        meta["location"] = location

    else:
        code = {
            400: errors.Errors.Internal,  # JSON response should have been returned
            401: errors.Errors.Unauthenticated,
            403: errors.Errors.PermissionDenied,
            404: errors.Errors.BadRoute,
            429: errors.Errors.ResourceExhausted,
            502: errors.Errors.Unavailable,
            503: errors.Errors.Unavailable,
            504: errors.Errors.Unavailable,
        }.get(status, errors.Errors.Unknown)

        message = f'Error from intermediary with HTTP status code {status} "{reason}"'
        meta["body"] = body

    return TwirpServerException(code=code, message=message, meta=meta, status=status)


def twirp_error_of_response(
    status: int, reason: str | None, headers: Mapping[str, str], body: bytes
) -> TwirpServerException:
    """Build the exception for an HTTP reply other than 200.

    A Twirp error is a JSON object with a string `code`, a `msg` and an optional `meta`
    (https://twitchtv.github.io/twirp/docs/spec_v7.html#errors). Any other reply, e.g. from a
    proxy, is an error from an intermediary, whatever its body.

    A redirect (3xx) is also treated as an error from an intermediary, and not followed: a Twirp
    server never redirects, and following one would resend the POST as a GET without its body.

    Args:
        status: HTTP status code.
        reason: HTTP reason phrase, if any.
        headers: Reply headers; only `Location` is read.
        body: Reply body, raw.

    Returns:
        The Twirp error, else the error from `twirp_error_from_intermediary`.
    """
    text = body.decode(errors="replace")
    if not 300 <= status < 400:
        try:
            err: object = json.loads(body)
        except ValueError:
            err = None
        if isinstance(err, dict):
            err = cast(dict[str, object], err)
            code, msg, meta = err.get("code"), err.get("msg"), err.get("meta")
            if isinstance(code, str):
                meta = (
                    cast(dict[object, object], meta) if isinstance(meta, dict) else {}
                )
                return TwirpServerException(
                    code=code,
                    message=msg if isinstance(msg, str) else "",
                    # the spec says `meta` values are strings
                    meta={str(k): str(v) for k, v in meta.items()},
                    status=status,
                )
    return twirp_error_from_intermediary(status, reason, headers, text)


def decode_response[M: Message](
    headers: Mapping[str, str], body: bytes, response_obj: type[M]
) -> M:
    """Decode a 200 reply into the response message.

    A Twirp reply carries the message as protobuf, with `Content-Type: application/protobuf`
    when the request was protobuf (https://twitchtv.github.io/twirp/docs/spec_v7.html).
    Anything else, e.g. an HTML page from a proxy, is not a usable reply.

    Args:
        headers: Reply headers; only `Content-Type` is read.
        body: Reply body, raw.
        response_obj: The response message type.

    Returns:
        The decoded message.

    Raises:
        TwirpServerException: `internal`, if the reply is not protobuf or does not decode.
    """
    content_type = headers.get("Content-Type", "")
    if content_type.split(";")[0].strip().lower() != "application/protobuf":
        raise TwirpServerException(
            code=errors.Errors.Internal,
            message=f"reply to a protobuf request has Content-Type {content_type!r}",
            status=200,
        )
    response = response_obj()
    try:
        response.ParseFromString(body)
    except DecodeError as e:
        raise TwirpServerException(
            code=errors.Errors.Internal,
            message=f"reply does not decode as {response_obj.__name__}: {e}",
            status=200,
        ) from e
    return response
