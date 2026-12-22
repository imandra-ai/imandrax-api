# Conformance test of the MIR printers

Tests the clients' MIR printers against section 6.1 of
[`docs/dev-language-api.md`](../../docs/dev-language-api.md), and against each other.

Run `make test`, or `make help` for the other recipes.

Requires the OCaml setup of this repo, `uv`, and Node >= 22. No server is needed. The test is not part
of CI or `dune runtest`.

## Checks

An OCaml program builds and encodes terms, and sends them to an **adapter** for each client. The adapter
decodes and prints them using the client's library.

- **Fixed cases**: terms with their expected output, from the spec.
- **Width**: setting a width changes only whitespace. Uses random terms.
- **Random agreement**: two clients print the same random terms identically, for both uid
  styles and all combinations of the type arguments, sequences and sharing options. Widths are not
  compared, because the spec lets each client choose its line breaks.

If two clients differ, check the spec to see which is wrong. If the spec does not cover the case, update
it and add a fixed case.

Overrides and inlined lambdas are not tested here. They are covered by each client's unit tests.

## Settings

| Environment variable            | Meaning                                 |
| ------------------------------- | --------------------------------------- |
| `MIR_PRINTER_CONFORMANCE_COUNT` | number of random terms, 2000 by default |
| `QCHECK_SEED`                   | random seed; printed by every run       |

## Adding a client

Write an adapter and add a recipe for it. It reads requests from stdin, one per line:

```
<term|type> <options> <the value in twine, in hex>
```

For each request, it writes one line to stdout and flushes: the printed text as UTF-8, in hex.

Options are comma-separated, or `default` if there are none:

| Option           | Meaning                        | Without it   |
| ---------------- | ------------------------------ | ------------ |
| `short`          | short uid names                | full names   |
| `width=<n>`      | break lines to fit `n` columns | one line     |
| `type_arguments` | show type arguments            | hide them    |
| `no_sequences`   | print only the last of `a; b`  | print it all |
| `sharing`        | label repeated subterms        | no labels    |

If no printer option is given, use the client's default string conversion (`str`, `toString`), so that it
is tested too. On an unexpected error, the adapter should exit. The test reports a failure and restarts
it.
