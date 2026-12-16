import requests

from . import exceptions
from . import errors


class TwirpClient(object):
    def __init__(
        self, address, server_path_prefix: str, session=requests.Session(), timeout=5
    ):
        self._address = address
        self._timeout = timeout
        # prefix used for RPCs
        self._server_path_prefix = server_path_prefix
        # use a session for cookie persistence and such
        self._session = session

    def _make_request(self, *, url, ctx, request, response_obj, **kwargs):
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
                response = response_obj()
                response.ParseFromString(resp.content)
                return response
            raise exceptions.twirp_error_of_response(
                resp.status_code, resp.reason, resp.headers, resp.content
            )
        except requests.exceptions.Timeout as e:
            raise exceptions.TwirpServerException(
                code=errors.Errors.DeadlineExceeded,
                message=str(e),
                meta={"original_exception": e},
            )
        except requests.exceptions.ConnectionError as e:
            raise exceptions.TwirpServerException(
                code=errors.Errors.Unavailable,
                message=str(e),
                meta={"original_exception": e},
            )
