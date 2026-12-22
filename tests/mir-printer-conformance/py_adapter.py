"""Python adapter for the MIR printer conformance test"""

import sys
from typing import Any

from imandrax_api import lib
from imandrax_api.lib import twine
from imandrax_api.v2.mir import Term, Type, term_of_lib, type_of_lib
from imandrax_api.v2.mir_printer import TermPrinter
from imandrax_api.v2.uid_print_style import uid_style


def decode(kind: str, data: bytes) -> Term | Type:
    d = twine.Decoder(data)
    match kind:
        case "term":
            return term_of_lib(lib.Mir_Term_of_twine(d=d, off=d.entrypoint()))
        case "type":
            return type_of_lib(lib.Mir_Type_of_twine(d=d, off=d.entrypoint()))
        case _:
            sys.exit(f"unknown kind: {kind}")


def reply(kind: str, options: str, data: bytes) -> str:
    kwargs: dict[str, Any] = {}
    style = "full"
    for option in options.split(","):
        name, _, value = option.partition("=")
        match name:
            case "default":
                pass
            case "short":
                style = "short"
            case "width":
                kwargs["width"] = int(value)
            case "type_arguments" | "sharing":
                kwargs[name] = True
            case "no_sequences":
                kwargs["sequences"] = False
            case _:
                sys.exit(f"unknown option: {option}")
    with uid_style(style):
        x = decode(kind, data)
        # The defaults have to be those of `str`
        return TermPrinter(**kwargs).to_string(x) if kwargs else str(x)


for line in sys.stdin:
    kind, options, data = line.split()
    print(reply(kind, options, bytes.fromhex(data)).encode().hex(), flush=True)
