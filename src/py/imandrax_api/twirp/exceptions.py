from collections.abc import Mapping

from google.protobuf.message import DecodeError, Message

try:
    import http.client as httplib
except ImportError:
    import httplib

try:
    import ujson as json
except ImportError:
    import json

from . import errors



class TwirpServerException(httplib.HTTPException):
    def __init__(self, *, code, message, meta={}):
        try:
            self._code = errors.Errors(code)
        except ValueError:
            self._code = errors.Errors.Unknown
        self._message = message
        self._meta = meta
        super(TwirpServerException, self).__init__(message, meta)

    @property
    def code(self):
        if isinstance(self._code, errors.Errors):
            return self._code
        return errors.Errors.Unknown

    @property
    def message(self):
        return self._message

    @property
    def meta(self):
        return self._meta

    def to_dict(self):
        err = {
            "code": self._code.value,
            "msg": self._message,
            "meta": {}
        }
        for k, v in self._meta.items():
            err["meta"][k] = str(v)
        return err

    def to_json_bytes(self):
        return json.dumps(self.to_dict()).encode('utf-8')

    @staticmethod
    def from_json(err_dict):
        return TwirpServerException(
            code=err_dict.get('code', errors.Errors.Unknown),
            message=err_dict.get('msg',''),
            meta=err_dict.get('meta',{}),
        )

def InvalidArgument(*, argument, error):
    return TwirpServerException(
        code=errors.Errors.InvalidArgument,
        message="{} {}".format(argument, error),
        meta={
            "argument":argument
        }
    )

def RequiredArgument(*, argument):
    return InvalidArgument(
        argument=argument,
        error="is required"
    )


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
    meta: dict[str, str | None] = {
        'http_error_from_intermediary': 'true',
        'status_code': str(status),
    }

    if 300 <= status < 400:
        # twirp uses POST which should not redirect
        code = errors.Errors.Internal
        location = headers.get('location')
        message = 'unexpected HTTP status code %d "%s" received, Location="%s"' % (
            status,
            reason,
            location,
        )
        meta['location'] = location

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

        message = 'Error from intermediary with HTTP status code %d "%s"' % (
            status,
            reason,
        )
        meta['body'] = body

    return TwirpServerException(code=code, message=message, meta=meta)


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
            err = json.loads(body)
        except ValueError:
            err = None
        if isinstance(err, dict) and isinstance(err.get("code"), str):
            meta = err.get("meta")
            return TwirpServerException(
                code=err["code"],
                message=err.get("msg") or "",
                meta=meta if isinstance(meta, dict) else {},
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
            message="reply to a protobuf request has Content-Type %r" % content_type,
        )
    response = response_obj()
    try:
        response.ParseFromString(body)
    except DecodeError as e:
        raise TwirpServerException(
            code=errors.Errors.Internal,
            message="reply does not decode as %s: %s" % (response_obj.__name__, e),
        ) from e
    return response
