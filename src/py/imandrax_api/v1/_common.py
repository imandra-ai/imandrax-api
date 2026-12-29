from .. import api_types_version
from .._errors import ImandraXError
from ..twirp.context import Context
from ..twirp.errors import Errors
from ..twirp.exceptions import TwirpServerException

url_dev = "https://api.dev.imandracapital.com/internal/imandrax/"
url_prod = "https://api.imandra.ai/internal/imandrax/"


class ClientClosedError(ImandraXError):
    """A request was made on a client that has already been closed"""


class EndSessionError(ImandraXError):
    """`end_session` failed when the client exited"""

    def __init__(self, session_id: str) -> None:
        super().__init__(f"error while ending session {session_id}")
        self.session_id = session_id


class ApiVersionMismatchError(ImandraXError):
    """The server rejected the client's API version"""


def api_version_error(ex: TwirpServerException) -> ApiVersionMismatchError | None:
    """The error to raise if `ex`, from `create_session` or `open_session`, is an API version
    mismatch

    A 404 from an intermediary may also be a wrong URL, so its message says to check the URL.
    """
    msg = f"API version mismatch: the server rejected API version {api_types_version.api_types_version}. Try upgrading the imandrax-api package."
    if ex.code == Errors.InvalidArgument and not is_session_not_found(ex):
        return ApiVersionMismatchError(msg)
    if (
        ex.code == Errors.BadRoute
        and ex.meta.get("http_error_from_intermediary") == "true"
    ):
        return ApiVersionMismatchError(f"{msg} If it is the latest, check the URL.")
    return None


def check_timeout(timeout: object, default: float) -> float:
    """`timeout`, or `default` when it is `None`; a timeout is a positive number of seconds

    An invalid timeout is the caller's error: it raises before any request is sent.

    Raises:
        TypeError: `timeout` is not a number, or is a `bool`.
        ValueError: `timeout` is zero, negative or NaN.
    """
    if timeout is None:
        return default
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
        raise TypeError(f"timeout must be a number of seconds, got {timeout!r}")
    if not timeout > 0:  # also rejects NaN
        raise ValueError(f"timeout must be positive, got {timeout!r}")
    return timeout


def mk_context() -> Context:
    """Build a request context with the appropriate headers"""
    return Context(headers={"x-api-version": api_types_version.api_types_version})


def is_session_not_found(ex: TwirpServerException) -> bool:
    """Whether `ex` says the session is missing or expired"""
    # TODO:
    # The server currently surfaces an expired/missing session as a generic
    # internal error; the only stable signal is the substring in the message.
    # The phrasing has differed between RPCs and server versions:
    #   - SessionManager.open_session  -> "InvalidSession" (prod v21.1, 2026-12-16);
    #                                     "Unknown session" before
    #   - other session-bearing RPCs   -> "Session not found"
    # Replace with a typed code check once the server is updated.
    msg: str = ex.message  # type: ignore
    return (
        "Session not found" in msg
        or "Unknown session" in msg
        or "InvalidSession" in msg
    )
