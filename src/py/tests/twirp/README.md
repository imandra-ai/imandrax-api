# Twirp transport tests

Tests for the Twirp transport in `imandrax_api/twirp/` (vendored from [twirpy](https://github.com/verloop/twirpy)): `TwirpClient._make_request` and its async twin, which every RPC goes through. They check what the client sends and how it turns each reply, or the lack of one, into a result or a `TwirpServerException`.

## What Twirp says, and what we chose

- `test_twirp_*.py`: behavior Twirp defines. Each file's docstring links the section it follows.
- The other `test_*.py`: our own choices, which Twirp says nothing about

Sources:

- Spec: <https://twitchtv.github.io/twirp/docs/spec_v7.html>
- Errors guide, "HTTP Errors from Intermediary Proxies": <https://twitchtv.github.io/twirp/docs/errors.html#http-errors-from-intermediary-proxies>
