"""The client's errors derive from `ImandraXError`"""
# ai-disclosure: ai-generated

from imandrax_api import v1, v2
from imandrax_api.twirp.exceptions import TwirpServerException


def test_errors_derive_from_imandrax_error() -> None:
    for name in v2.errors.__all__:
        assert issubclass(getattr(v2, name), v2.ImandraXError), name
    assert v2.TwirpServerException is TwirpServerException
    assert v1.ClientClosedError is v2.ClientClosedError
    assert issubclass(v1.EndSessionError, v2.ImandraXError)
