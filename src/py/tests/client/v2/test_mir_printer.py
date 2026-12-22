"""The term printer, without a server"""

# ai-disclosure: autonomous

import re
import runpy
import sys
from pathlib import Path
from typing import Any, override

import pytest
from hypothesis import given
from hypothesis import strategies as st

from imandrax_api import lib
from imandrax_api.v2 import _pp_operator_data
from imandrax_api.v2.mir import (
    AppliedSymbol,
    Apply,
    DefinedFunctionKind,
    FunctionDefinition,
    Symbol,
    Term,
    Uid,
    Var,
    Variable,
    term_of_lib,
    type_of_lib,
)
from imandrax_api.v2.mir_printer import (
    Doc,
    Precedence,
    TermPrinter,
    concat,
    pprint,
    text,
)
from imandrax_api.v2.uid_print_style import uid_style

type RawTerm = lib.Mir_Term
type RawType = lib.Mir_Type

# Building raw terms
# ==================


def uid(name: str) -> lib.Uid:
    return lib.Uid(name=name, view=lib.Uid_view_Persistent())


def hashed_uid(name: str) -> lib.Uid:
    """A uid with a content hash, which prints as `name/AA`"""
    cname = lib.Cname_t_(name=name, chash=b"\0", is_key=True)
    return lib.Uid(name=name, view=lib.Uid_view_Cname(cname=cname))


def ty(name: str, *args: RawType) -> RawType:
    return lib.Mir_Type(view=lib.Ty_view_view_Constr(args=(uid(name), list(args))))


def tyvar(name: str) -> RawType:
    return lib.Mir_Type(view=lib.Ty_view_view_Var(arg=uid(name)))


def arrow(a: RawType, b: RawType) -> RawType:
    return lib.Mir_Type(view=lib.Ty_view_view_Arrow(args=(None, a, b)))


def product(*ts: RawType) -> RawType:
    return lib.Mir_Type(view=lib.Ty_view_view_Tuple(arg=list(ts)))


T = ty("t")


def sym(id: str | lib.Uid, type_arguments: list[RawType] | None = None):
    schema = lib.Common_Type_schema_t_poly[RawType](params=[], ty=T)
    typed = lib.Common_Typed_symbol_t_poly(
        id=uid(id) if isinstance(id, str) else id, ty=schema
    )
    return lib.Common_Applied_symbol_t_poly(sym=typed, args=type_arguments or [], ty=T)


def term(view: lib.Mir_Term_view[RawTerm, RawType]) -> RawTerm:
    return lib.Mir_Term(view=view, ty=T, sub_anchor=None)


def build(x: Any, refs: dict[str, RawTerm]) -> RawTerm:
    """The raw term `x` describes: a string is a variable, and an int a literal"""

    def b(y: Any) -> RawTerm:
        return build(y, refs)

    def rows(d: dict[str, Any]):
        return [(sym(f), b(y)) for f, y in d.items()]

    match x:
        case ["ref", name]:
            return refs[name]
        case int():
            return term(lib.Mir_Term_view_Const(arg=lib.Const_Const_z(arg=x)))
        case ["real", n, d]:
            return term(lib.Mir_Term_view_Const(arg=lib.Const_Const_q(arg=(n, d))))
        case ["float", v]:
            return term(lib.Mir_Term_view_Const(arg=lib.Const_Const_float(arg=v)))
        case ["bool", v]:
            return term(lib.Mir_Term_view_Const(arg=lib.Const_Const_bool(arg=v)))
        case ["str", v]:
            return term(lib.Mir_Term_view_Const(arg=lib.Const_Const_string(arg=v)))
        case str():
            return var(x)
        case ["sym", name]:
            return term(lib.Mir_Term_view_Sym(arg=sym(name)))
        case ["app", f, *args]:
            fn = b(["sym", f]) if isinstance(f, str) else b(f)
            return term(lib.Mir_Term_view_Apply(f=fn, l=[b(a) for a in args]))
        case ["if", c, t, e]:
            return term(lib.Mir_Term_view_If(args=(b(c), b(t), b(e))))
        case ["seq", *ts, last]:
            return term(lib.Mir_Term_view_Sequence(args=([b(t) for t in ts], b(last))))
        case ["tuple", *ts]:
            return term(lib.Mir_Term_view_Tuple(l=[b(t) for t in ts]))
        case ["con", c, *args]:
            return term(
                lib.Mir_Term_view_Construct(
                    c=sym(c), args=[b(a) for a in args], labels=None
                )
            )
        case ["labelled", c, args]:
            return term(
                lib.Mir_Term_view_Construct(
                    c=sym(c),
                    args=[b(a) for a in args.values()],
                    labels=[uid(l) for l in args],
                )
            )
        case ["destruct", c, i, t]:
            return term(lib.Mir_Term_view_Destruct(c=sym(c), i=i, t=b(t)))
        case ["is_a", c, t]:
            return term(lib.Mir_Term_view_Is_a(c=sym(c), t=b(t)))
        case ["field", f, t]:
            return term(lib.Mir_Term_view_Field(f=sym(f), t=b(t)))
        case ["tuple_field", i, t]:
            return term(lib.Mir_Term_view_Tuple_field(i=i, t=b(t)))
        case ["record", d]:
            return term(lib.Mir_Term_view_Record(rows=rows(d), rest=None))
        case ["update", t, d]:
            return term(lib.Mir_Term_view_Record(rows=rows(d), rest=b(t)))
        case ["case", u, arms, default]:
            return term(
                lib.Mir_Term_view_Case(
                    u=b(u),
                    cases=[(sym(c), b(t)) for c, t in arms],
                    default=None if default is None else b(default),
                )
            )
        case _:
            raise ValueError(f"unknown term: {x}")


def raw_var(name: str) -> lib.Mir_Var:
    return lib.Common_Var_t_poly(id=uid(name), ty=T)


def var(name: str) -> RawTerm:
    return term(lib.Mir_Term_view_Var(arg=raw_var(name)))


def mk(x: Any, **refs: RawTerm) -> Term:
    return term_of_lib(build(x, refs))


# Terms
# =====

CASES: list[tuple[Any, str]] = [
    # Constants
    (-1, "-1"),
    (["real", 3, 1], "3.0"),
    (["real", -1, 2], "-1.0 /. 2.0"),
    (["float", 1.0], "1.0"),
    (["float", 1.5e-07], "1.5e-07"),
    (["float", 0.0001], "0.0001"),
    (["float", 1000000000000000.0], "1000000000000000.0"),
    (["float", 1e16], "1e+16"),
    (["float", -1.25e300], "-1.25e+300"),
    (["bool", True], "true"),
    (["str", 'a"b\\\n\x01é'], '"a\\"b\\\\\\n\\001é"'),
    # Applications
    (["app", "f", -1, "x"], "f (-1) x"),
    (["app", "f", ["app", "g", "x"]], "f (g x)"),
    (["app", "f"], "f"),
    (["app", ["app", "f", "x"], "y"], "(f x) y"),
    (["app", ["field", "g", "r"], "y"], "r.g y"),
    # Operators
    (["app", "*", ["app", "+", "x", "y"], "x"], "(x + y) * x"),
    (["app", "+", ["app", "*", "x", "y"], "x"], "x * y + x"),
    (["app", "-", ["app", "-", "x", "y"], "z"], "x - y - z"),
    (["app", "-", "x", ["app", "-", "y", "z"]], "x - (y - z)"),
    (["app", "**", ["app", "**", "x", "y"], "z"], "(x ** y) ** z"),
    (["app", "@", "x", ["app", "@", "y", "z"]], "x @ y @ z"),
    (["app", "mod", ["app", "/", "x", 2], 3], "x / 2 mod 3"),
    (["app", "!=", "x", "y"], "x != y"),
    (
        ["app", "implies", ["app", "implies", "a", "b"], ["app", "||", "c", "d"]],
        "(a ==> b) ==> c || d",
    ),
    (["app", "implies", "a", ["app", "implies", "b", "c"]], "a ==> b ==> c"),
    (["app", "explies", ["app", "explies", "a", "b"], "c"], "a <== b <== c"),
    (["app", "iff", ["app", "iff", "a", "b"], "c"], "(a <==> b) <==> c"),
    (["app", "iff", "a", ["app", "iff", "b", "c"]], "a <==> (b <==> c)"),
    (
        [
            "app",
            "&&",
            ["app", "&&", "a", "b"],
            ["app", "&&", "c", ["app", "||", "d", "e"]],
        ],
        "a && b && c && (d || e)",
    ),
    (["app", "~-", ["app", "f", "x"]], "-f x"),
    (["app", "~-", ["app", "~-", "x"]], "-(-x)"),
    (["app", "~-.", ["app", "+.", "x", "y"]], "-.(x +. y)"),
    (["app", "*.", "x", ["real", 1, 2]], "x *. (1.0 /. 2.0)"),
    # Names
    (["app", "+", "x"], "(+) x"),
    (
        ["app", "fold", ["sym", "*"], ["sym", "mod"], ["sym", "implies"]],
        "fold ( * ) (mod) (==>)",
    ),
    (["app", "Real.<", "x", "y"], "Real.(<) x y"),
    (["app", "Été.+.", "x", "y"], "Été.(+.) x y"),
    (["app", "let*", "x", "y"], "( let* ) x y"),
    (["app", "M.and+", "x", "y"], "M.(and+) x y"),
    (["app", "letter", "x", "y"], "letter x y"),
    (["app", "+!", ["app", "*!", "x", "y"], "z"], "x *! y +! z"),
    (["app", "List.map", ["sym", "f"], "l"], "List.map f l"),
    (["app", "$lambda_1", "x", "y"], "$lambda_1 x y"),
    # Conditionals, fields, tuples and sequences
    (
        ["if", "a", ["seq", "b", "c"], ["if", "d", 1, 2]],
        "if a then (b; c) else if d then 1 else 2",
    ),
    (["app", "+", ["if", "a", 1, 2], 3], "(if a then 1 else 2) + 3"),
    (["field", "a", ["if", "x", "y", "z"]], "(if x then y else z).a"),
    (["field", "a", ["app", "f", "x"]], "(f x).a"),
    (["field", "b", ["field", "a", "r"]], "r.a.b"),
    (["tuple_field", 1, "p"], "p.1"),
    (["tuple", ["if", "a", 1, 2], ["tuple", 3, 4]], "((if a then 1 else 2), (3, 4))"),
    (["seq", "a", "b", "c"], "a; b; c"),
    # Constructors
    (["con", "Some", ["con", "Some", "x"]], "Some (Some x)"),
    (["con", "Pair", ["app", "f", "x"], "y"], "Pair (f x, y)"),
    (["labelled", "A", {"x": 1, "y": ["seq", "a", "b"]}], "A { x = 1; y = (a; b) }"),
    (["app", "f", ["labelled", "A", {"x": 1}]], "f (A { x = 1 })"),
    (["con", "[]"], "[]"),
    (["con", "::", 1, ["con", "::", 2, ["con", "[]"]]], "[1; 2]"),
    (["con", "::", 1, ["con", "::", 2, "l"]], "1 :: 2 :: l"),
    (["app", "f", ["con", "::", ["app", "+", "x", 1], "l"]], "f (x + 1 :: l)"),
    (["destruct", "Some", 0, ["app", "f", "x"]], "Option.get (f x)"),
    (
        ["app", "f", ["destruct", "::", 0, ["destruct", "::", 1, "l"]]],
        "f (List.hd (List.tl l))",
    ),
    (["destruct", "C", 2, "x"], "Destruct(C, 2, x)"),
    (["is_a", "::", ["app", "f", "x"]], "f x <> []"),
    (["app", "not", ["is_a", "[]", "x"]], "not (x = [])"),
    (["app", "not", ["is_a", "C", "x"]], "not (Is_a(C, x))"),
    (["case", "x", [["::", 1], ["B", 2]], 3], "Case(x, [((::), 1); (B, 2)], 3)"),
    (["case", "x", [["A", 1]], None], "Case(x, [(A, 1)])"),
    # Records
    (["record", {"a": 1, "b": "x"}], "{ a = 1; b = x }"),
    (["update", ["app", "f", "x"], {"a": 1, "b": 2}], "{ (f x) with a = 1; b = 2 }"),
]


@pytest.mark.parametrize(("x", "expected"), CASES, ids=[c[1] for c in CASES])
def test_term(x: Any, expected: str) -> None:
    assert str(mk(x)) == expected


OPTION_CASES: list[tuple[Any, dict[str, Any], str]] = [
    (["seq", "a", "b", "c"], {"sequences": False}, "c"),
    (["app", "f", ["seq", "a", -1]], {"sequences": False}, "f (-1)"),
    (["app", "f", ["app", "g", "x", "y"], "z"], {"width": 11}, "f (g x y) z"),
    (["app", "f", ["app", "g", "x", "y"], "z"], {"width": 10}, "f\n  (g x y)\n  z"),
    (
        ["app", "&&", ["app", "=", "a", 1], ["app", "&&", ["app", "=", "b", 2], "c"]],
        {"width": 12},
        "a = 1\n&& b = 2\n&& c",
    ),
    # Lines inside the parentheses of a sequence are indented by the keyword before it
    (
        ["if", ["seq", "aaaa", "b"], ["seq", "cccc", "d"], ["if", "x", "y", "zzzz"]],
        {"width": 11},
        "if (aaaa;\n    b)\nthen (cccc;\n      d)\nelse if x\n  then y\n  else zzzz",
    ),
    # Lines inside an operand are indented by the operator before it
    (
        ["app", "&&", "a", ["if", "b", ["app", "f", "x"], ["app", "g", "x"]]],
        {"width": 16},
        "a\n&& (if b\n    then f x\n    else g x)",
    ),
    (
        ["app", "+", ["if", "b", "xxxx", "yyyy"], "z"],
        {"width": 12},
        "(if b\n then xxxx\n else yyyy)\n+ z",
    ),
    (
        ["app", "~-.", ["if", "b", "xxxx", "yyyy"]],
        {"width": 12},
        "-.(if b\n   then xxxx\n   else yyyy)",
    ),
    (
        ["con", "::", "a", ["con", "::", ["if", "b", "xxxx", "yyyy"], "l"]],
        {"width": 16},
        "a\n:: (if b\n    then xxxx\n    else yyyy)\n:: l",
    ),
    (
        ["record", {"a": ["con", "::", 1, ["con", "::", 2, ["con", "[]"]]], "b": "x"}],
        {"width": 14},
        "{\n  a = [1; 2];\n  b = x\n}",
    ),
    (["if", "aaaa", "bbbb", "cccc"], {"width": 15}, "if aaaa\nthen bbbb\nelse cccc"),
    (
        ["tuple", ["app", "ff", ["app", "g", ["app", "h", "x"]]], "y"],
        {"width": 14},
        "(\n  ff\n    (g (h x)),\n  y\n)",
    ),
]


@pytest.mark.parametrize(("x", "options", "expected"), OPTION_CASES)
def test_options(x: Any, options: dict[str, Any], expected: str) -> None:
    assert TermPrinter(**options).to_string(mk(x)) == expected


def test_pprint(capsys: pytest.CaptureFixture[str]) -> None:
    x = "x" * 30
    pprint(mk(["app", "&&", x, x]))
    pprint(mk(["app", "&&", x, ["app", "&&", x, x]]))
    pprint(mk(["app", "&&", "a", "b"]), width=3)
    expected = [f"{x} && {x}", x, f"&& {x}", f"&& {x}", "a", "&& b"]
    assert capsys.readouterr().out.splitlines() == expected


@pytest.mark.parametrize(
    ("name", "full", "short"),
    [
        ("@", "(@/AA) x y", "x @ y"),
        ("Real.<", "Real.(</AA) x y", "Real.(<) x y"),
        ("explies", "explies/AA x y", "x <== y"),
    ],
)
def test_operator_with_a_hash(name: str, full: str, short: str) -> None:
    """It is infix only if its name prints without the hash"""
    op = term(lib.Mir_Term_view_Sym(arg=sym(hashed_uid(name))))
    t = mk(["app", ["ref", "op"], "x", "y"], op=op)
    assert str(t) == full
    with uid_style("short"):
        assert str(t) == short


def test_operator_table_is_up_to_date() -> None:
    root = Path(__file__).parents[5]
    gen = runpy.run_path(str(root / "scripts/gen_pp_operator_data.py"))
    assert gen["PYTHON"].read_text() == gen["python"](gen["OPERATORS"])
    assert gen["TYPESCRIPT"].read_text() == gen["typescript"](gen["OPERATORS"])


# Types
# =====


def test_types() -> None:
    a, b, int_ = tyvar("a"), tyvar("'b"), ty("int")
    for t, expected in [
        (arrow(a, arrow(b, int_)), "'a -> 'b -> int"),
        (arrow(arrow(a, b), int_), "('a -> 'b) -> int"),
        (arrow(product(a, b), int_), "'a * 'b -> int"),
        (product(product(a, b), arrow(a, b)), "('a * 'b) * ('a -> 'b)"),
        (ty("list", ty("option", int_)), "int option list"),
        (ty("list", product(a, int_)), "('a * int) list"),
        (ty("map", arrow(a, b), int_), "('a -> 'b, int) map"),
    ]:
        assert str(type_of_lib(t)) == expected


def test_type_arguments() -> None:
    args = [ty("int"), ty("list", ty("bool"))]
    f = term_of_lib(term(lib.Mir_Term_view_Sym(arg=sym("f", args))))
    assert str(f) == "f"
    assert TermPrinter(type_arguments=True).to_string(f) == "f<int, bool list>"


# Grouping
# ========

OPERATORS = [
    "**",
    "*",
    "mod",
    "+",
    "-",
    "::",
    "@",
    "^",
    "=",
    "<",
    "&&",
    "||",
    "==>",
    "<==",
    "<==>",
]
TOKEN = re.compile(r"\s*([()]|\w+|[^\s\w()]+)")
type Tree = str | tuple[str, Tree, Tree]


def level_of(op: str) -> int:
    for i, l in enumerate(_pp_operator_data.INFIX_OPERATORS):
        if op in l.names:
            return i
    prefixes = [
        (p, i)
        for i, l in enumerate(_pp_operator_data.INFIX_OPERATORS)
        for p in l.prefixes
        if op[0] == p
    ]
    return 0 if op == "**" else prefixes[0][1]


def parse(s: str) -> Tree:
    """Read infix operators back, by precedence climbing"""
    tokens: list[str] = TOKEN.findall(s)

    def atom() -> Tree:
        tok = tokens.pop(0)
        if tok != "(":
            return tok
        t = expr(len(_pp_operator_data.INFIX_OPERATORS))
        assert tokens.pop(0) == ")"
        return t

    def expr(loosest: int) -> Tree:
        left = atom()
        while tokens and tokens[0] != ")" and (l := level_of(tokens[0])) <= loosest:
            op = tokens.pop(0)
            assoc = _pp_operator_data.INFIX_OPERATORS[l].associativity
            left = (op, left, expr(l if assoc == "right" else l - 1))
            if assoc == "none" and tokens and tokens[0] != ")":
                assert level_of(tokens[0]) != l, "a non-associative operator chains"
        return left

    result = expr(len(_pp_operator_data.INFIX_OPERATORS))
    assert not tokens
    return result


def flat(t: Tree) -> Any:
    """Forget how `&&` and `||` are nested: they are associative, and print as one chain"""
    if isinstance(t, str):
        return t
    op, a, b = t[0], flat(t[1]), flat(t[2])
    if op not in ("&&", "||"):
        return (op, a, b)
    parts: list[Any] = []
    for x in (a, b):
        parts += x[1:] if isinstance(x, tuple) and x[0] == op else [x]
    return (op, *parts)


def raw_tree(t: Tree) -> Any:
    if isinstance(t, str):
        return t
    op, a, b = t
    return ["con" if op == "::" else "app", op, raw_tree(a), raw_tree(b)]


trees: st.SearchStrategy[Tree] = st.recursive(
    st.sampled_from(["x", "y", "z"]),
    lambda sub: st.tuples(st.sampled_from(OPERATORS), sub, sub),
    max_leaves=12,
)


@given(trees, st.integers(1, 30))
def test_grouping_reads_back(t: Tree, width: int) -> None:
    u = mk(raw_tree(t))
    assert flat(parse(str(u))) == flat(t)
    broken = TermPrinter(width=width).to_string(u)
    assert broken.split() == str(u).split() and "\n" not in str(u)


# Large terms
# ===========


def test_long_lists_and_chains() -> None:
    xs: Any = build(["con", "[]"], {})
    chain_left = chain_right = build("x", {})
    x = build("x", {})
    n = 3000
    for _ in range(n):
        xs = build(["con", "::", ["ref", "x"], ["ref", "xs"]], {"x": x, "xs": xs})
        chain_left = build(
            ["app", "&&", ["ref", "l"], ["ref", "x"]], {"x": x, "l": chain_left}
        )
        chain_right = build(
            ["app", "||", ["ref", "x"], ["ref", "r"]], {"x": x, "r": chain_right}
        )
    # Converting a lib term is recursive, unlike printing these
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(100_000)
    try:
        ts = [term_of_lib(t) for t in (xs, chain_left, chain_right)]
    finally:
        sys.setrecursionlimit(limit)
    assert str(ts[0]) == f"[{'; '.join('x' * n)}]"
    assert str(ts[1]) == " && ".join("x" * (n + 1))
    assert str(ts[2]) == " || ".join("x" * (n + 1))


def test_sharing_keeps_the_output_small() -> None:
    t = build("x", {})
    for _ in range(60):
        t = build(["app", "f", ["ref", "t"], ["ref", "t"]], {"t": t})
    printed = TermPrinter(sharing=True).to_string(term_of_lib(t))
    assert len(printed) < 2000


def test_sharing() -> None:
    p = TermPrinter(sharing=True)
    small = build(["app", "g", "x", "y"], {})
    big = build(["app", "+", ["app", "g", "x", "y"], ["app", "g", "y", "x"]], {})
    twice: Any = ["app", "*", ["ref", "s"], ["ref", "s"]]
    assert str(mk(twice, s=big)) == "(g x y + g y x) * (g x y + g y x)"
    assert p.to_string(mk(twice, s=big)) == "(g x y + g y x as #1) * #1"
    assert p.to_string(mk(twice, s=small)) == "g x y * g x y"


def test_label_is_defined_before_it_is_used() -> None:
    s = build(["app", "f", *"xxxxxxxx"], {})
    for x, expected in [
        (["update", ["ref", "s"], {"a": ["ref", "s"]}], "{ (S as #1) with a = #1 }"),
        (
            ["case", ["ref", "s"], [["A", ["ref", "s"]]], None],
            "Case((S as #1), [(A, #1)])",
        ),
        (["app", ["field", "g", ["ref", "s"]], ["ref", "s"]], "(S as #1).g #1"),
    ]:
        printed = TermPrinter(sharing=True).to_string(mk(x, s=s))
        assert printed == expected.replace("S", "f x x x x x x x x")


def test_sharing_across_terms() -> None:
    s = build(["app", "f", *(["x"] * 8)], {})
    t = term_of_lib(s)
    big = TermPrinter(sharing=True).to_strings([t, t])
    assert big == ["(f x x x x x x x x as #1)", "#1"]
    # Printing again starts from scratch
    p = TermPrinter(sharing=True)
    assert p.to_strings([t, t]) == p.to_strings([t, t])


def test_shared_transparent_term_is_defined() -> None:
    """`f` applied to nothing prints as `f`, but still has to define its label"""
    inner = build(["app", "f", *(["x"] * 8)], {})
    s = term(lib.Mir_Term_view_Apply(f=inner, l=[]))
    t = mk(["tuple", ["ref", "s"], ["ref", "s"]], s=s)
    printed = TermPrinter(sharing=True).to_string(t)
    assert printed == "((f x x x x x x x x as #1), #1)"


# Anonymous functions
# ===================


def lambda_(
    name: str, params: list[str], body: Any, **refs: RawTerm
) -> FunctionDefinition:
    """`name`, lifted from an anonymous function, with only the fields the printer reads"""
    f = object.__new__(FunctionDefinition)
    raw_kind = lib.Common_Fun_def_fun_kind_Fun_defined(is_macro=False, from_lambda=True)
    for field, value in {
        "name": Uid(uid(name)),
        "arguments": tuple(Variable.of_lib(raw_var(p)) for p in params),
        "body": mk(body, **refs),
        "kind": DefinedFunctionKind(is_macro=False, from_lambda=True, _raw=raw_kind),
    }.items():
        object.__setattr__(f, field, value)
    return f


def test_lambdas() -> None:
    inc = lambda_("$inc", ["x"], ["app", "+", "x", 1])
    # `fun y -> y * k`, which captures `k`
    mul = lambda_("$mul", ["k", "y"], ["app", "*", "y", "k"])
    # `fun x -> List.map (fun y -> y * (x + 1)) l`
    nested = lambda_(
        "$nested",
        ["l", "x"],
        [
            "app",
            "List.map",
            ["app", "$mul", ["app", "+", "x", 1]],
            "l",
        ],
    )
    defs = {f.name: f for f in (inc, mul, nested)}
    p = TermPrinter(inline_lambdas_with=defs.get)
    for x, by_name, inline in [
        (
            ["app", "map", ["sym", "$inc"], "l"],
            "map $inc l",
            "map (fun x -> x + 1) l",
        ),
        (
            ["app", "map", ["app", "$mul", -2]],
            "map ($mul (-2))",
            "map (fun y -> y * -2)",
        ),
        (
            ["app", "$nested", "k"],
            "$nested k",
            "fun x -> List.map (fun y -> y * (x + 1)) k",
        ),
        # What a variable stands for is read where the function was made, not where it is used
        (
            ["app", "$mul", ["app", "g", ["app", "$mul", "k"]]],
            "$mul (g ($mul k))",
            "fun y -> y * g (fun y -> y * k)",
        ),
        (["app", "$inc", "x"], "$inc x", "$inc x"),
    ]:
        assert str(mk(x)) == by_name
        assert p.to_string(mk(x)) == inline


def test_no_labels_where_captured_variables_are_replaced() -> None:
    # `fun x -> (s, s)`, where `s` has the captured variable `k`
    s = build(["app", "f", *"kkkkkkkk"], {})
    f = lambda_("$l", ["k", "x"], ["tuple", ["ref", "s"], ["ref", "s"]], s=s)
    p = TermPrinter(sharing=True, inline_lambdas_with={f.name: f}.get)
    k = "f k k k k k k k k"
    a = "f a a a a a a a a"
    assert p.to_strings([f.body, mk(["app", "$l", "a"])]) == [
        f"(({k} as #1), #1)",
        f"fun x -> ({a}, {a})",
    ]


# Overrides
# =========

TERM: Any = [
    "app",
    "&&",
    ["app", "=", ["field", "Side_a", "x"], ["con", "Side_Buy"]],
    ["app", "f", ["app", "nth", 1, "xs"]],
]


def test_override_names() -> None:
    class P(TermPrinter):
        @override
        def constructor(self, c: AppliedSymbol) -> Doc:
            return text(c.id.short_name.removeprefix("Side_"))

        @override
        def operator(self, s: AppliedSymbol) -> Doc:
            return text("and") if s.id.short_name == "&&" else super().operator(s)

    assert P().to_string(mk(TERM)) == "x.Side_a = Buy and f (nth 1 xs)"


class Args(TermPrinter):
    """Prints `nth i xs` as `ARG-i`, and `f t` as `t + t`"""

    @override
    def term(self, t: Term, prec: int) -> Doc:
        match t:
            case Apply(function=Symbol(symbol=s), arguments=(i, Var())) if (
                s.id.short_name == "nth"
            ):
                return concat(text("ARG-"), self.term(i, Precedence.ATOM))
            case Apply(function=Symbol(symbol=s), arguments=(u,)) if (
                s.id.short_name == "f"
            ):
                plus = mk(["app", "+", ["ref", "u"], ["ref", "u"]], u=u._raw)  # pyright: ignore[reportPrivateUsage]
                return super().term(plus, prec)
            case _:
                return super().term(t, prec)


def test_override_term() -> None:
    assert Args().to_string(mk(TERM)) == "x.Side_a = Side_Buy && ARG-1 + ARG-1"


def test_rewritten_term_gets_the_parentheses_of_its_context() -> None:
    t = mk(["app", "*", ["app", "f", ["app", "f", "x"]], 2])
    assert Args().to_string(t) == "(x + x + (x + x)) * 2"
