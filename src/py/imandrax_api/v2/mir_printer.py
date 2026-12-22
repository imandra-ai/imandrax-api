"""Printing MIR terms and types, in a IML-like representation"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from enum import IntEnum
from fractions import Fraction
from typing import assert_never

from imandrax_api._pretty import (
    Doc,
    concat,
    enclosed,
    group,
    line,
    line_or,
    nest,
    parens,
    render,
    separated,
    softline,
    text,
)

from ._pp_operator_data import INFIX_OPERATORS, OPERATOR_ALIASES, UNARY_OPERATORS, Level
from .mir import (
    AppliedSymbol,
    Apply,
    ArrowType,
    BoolConst,
    Case,
    Const,
    Constant,
    Construct,
    ConstructedType,
    DefinedFunctionKind,
    Destruct,
    Field,
    FloatConst,
    FunctionDefinition,
    If,
    IntConst,
    IsA,
    RationalConst,
    RealApproxConst,
    Record,
    Sequence,
    StringConst,
    Symbol,
    Term,
    Tuple,
    TupleField,
    TupleType,
    Type,
    TypeVariable,
    Uid,
    UidConst,
    Var,
    Variable,
)

__all__ = [
    "Doc",
    "Precedence",
    "TermPrinter",
    "concat",
    "enclosed",
    "group",
    "line",
    "line_or",
    "nest",
    "parens",
    "pprint",
    "render",
    "separated",
    "softline",
    "text",
]


class Precedence(IntEnum):
    """How tightly a term binds: it gets parentheses in a place that requires a higher level

    For example, `*` requires at least its own level on its left. `+` has a lower one, so
    `x + y` gets parentheses there: `(x + y) * z`.
    """

    ANY = 0
    """`a; b` and `fun x -> a`; required of a whole term, so nothing gets parentheses"""
    BRANCH = 1
    """`if a then b else c`; required of e.g. its branches"""
    ELEMENT = 2
    """Not the level of any term; required of e.g. the elements of a tuple"""
    # 10 to 29: infix operators, one level for each row of the operator table
    UNARY_MINUS = 30
    """`-a` and negative numbers"""
    APPLICATION = 40
    """`f a` and `C a`"""
    ATOM = 50
    """Names, other literals, `r.a` and anything in brackets; required of e.g. arguments"""


_LOOSEST_OPERATOR = 10

# Precedence of types
_ARROW = Precedence.ANY
_PRODUCT = Precedence.BRANCH
_TYPE_ATOM = Precedence.ELEMENT

# Operators
# =========

# The table goes from the tightest to the loosest operators, and levels the other way
_INFIX_LEVELS: dict[int, Level] = dict(
    enumerate(reversed(INFIX_OPERATORS), start=_LOOSEST_OPERATOR)
)
assert max(_INFIX_LEVELS) < Precedence.UNARY_MINUS
_LEVEL_OF_NAME: dict[str, int] = {
    name: n for n, level in _INFIX_LEVELS.items() for name in level.names
}
_LEVEL_OF_PREFIX: dict[str, int] = {
    prefix: n for n, level in _INFIX_LEVELS.items() for prefix in level.prefixes
}

# Users can define operators, so there is no list of all of them: any name made of these
# characters is one
_SYMBOLS = r"[!$%&*+\-./:<=>?@^|~#]+"
_SYMBOLIC_OPERATOR = re.compile(_SYMBOLS)
# e.g. `let*`, `and+`
_BINDING_OPERATOR = re.compile(rf"(let|and){_SYMBOLS}")


def _infix_level(op: str) -> int | None:
    """The level of an infix operator, `None` if `op` is not one"""
    if op in _LEVEL_OF_NAME:
        return _LEVEL_OF_NAME[op]
    if not _SYMBOLIC_OPERATOR.fullmatch(op):
        return None
    # As in OCaml, the first characters decide: `+!` is on the level of `+`
    prefixes = [p for p in _LEVEL_OF_PREFIX if op.startswith(p)]
    return _LEVEL_OF_PREFIX[max(prefixes, key=len)] if prefixes else None


def _is_operator(name: str) -> bool:
    """Whether `name`, without a module path, is an operator rather than an identifier"""
    return (
        name in _LEVEL_OF_NAME  # has the ones that are words, such as `mod`
        or _SYMBOLIC_OPERATOR.fullmatch(name) is not None
        or _BINDING_OPERATOR.fullmatch(name) is not None
    )


def _split_module_path(name: str) -> tuple[str, str]:
    """`("Real.", "<")` for `Real.<`, and `("", "<")` for `<`"""
    path, rest = "", name
    # Only a dot after a capitalised name ends a module: `+.` is an operator
    while rest[:1].isupper() and "." in rest:
        module, _, rest = rest.partition(".")
        path += f"{module}."
    return path, rest


def _operands_prec(level: int) -> tuple[int, int]:
    """What an operator on `level` requires of its left and right operands

    The side it associates to can have the same level: `-` is left-associative, so `(a - b) - c`
    is `a - b - c`, and `a - (b - c)` keeps its parentheses.
    """
    match _INFIX_LEVELS[level].associativity:
        case "left":
            return level, level + 1
        case "right":
            return level + 1, level
        case _:
            return level + 1, level + 1


def _infix_chain(operands: list[Doc], op: Doc, op_width: int) -> Doc:
    """`a op b op c`, on one line or with a line for each operand"""
    first, *rest = operands
    # Lines inside an operand start where the operand does, after `op` and a space
    rest = [nest(op_width + 1, x) for x in rest]
    return group(separated([first, *rest], concat(line, op, text(" "))))


def _operator_text(id: Uid) -> str:
    """What `id` is as an operator: its printed name, or the operator it is an alias of"""
    # The whole name, so that `Real.<` is not infix: `x < y` would read as comparing ints
    name = str(id)
    return OPERATOR_ALIASES.get(name, name)


def _name_as_value(id: Uid) -> str | None:
    """The name of an operator where it is not infix, e.g. `(+)` or `Real.(<)`, else `None`"""
    printed = str(id)
    if (alias := OPERATOR_ALIASES.get(printed)) is not None:
        return f"({alias})"
    path, name = _split_module_path(id.short_name)
    if not _is_operator(name):
        return None
    op = printed.removeprefix(path)  # unlike `name`, with the hash if it is printed
    # `(*` would start a comment, and `*)` end one
    return (
        f"{path}( {op} )" if op.startswith("*") or op.endswith("*") else f"{path}({op})"
    )


# Constants
# =========

_ESCAPES = {
    '"': '\\"',
    "\\": "\\\\",
    "\n": "\\n",
    "\t": "\\t",
    "\r": "\\r",
}
"""Characters that have to be escaped in a string literal, and how"""


def _string_literal(s: str) -> str:
    """`s` as it is written in IML, e.g. `"a\\"b"` for `a"b`"""

    def escape(c: str) -> str:
        if c in _ESCAPES:
            return _ESCAPES[c]
        return f"\\{ord(c):03d}" if ord(c) < 32 or ord(c) == 127 else c

    return f'"{"".join(map(escape, s))}"'


def _real_literal(x: Fraction) -> str:
    n, d = x.numerator, x.denominator
    return f"{n}.0" if d == 1 else f"{n}.0 /. {d}.0"


def const_to_string(c: Const) -> str:
    match c:
        case FloatConst(value=x):
            return repr(x)
        case StringConst(value=s):
            return _string_literal(s)
        case IntConst(value=n):
            return str(n)
        case RationalConst(value=x):
            return _real_literal(x)
        case RealApproxConst(value=s):
            return s
        case UidConst(uid=u):
            return str(u)
        case BoolConst(value=b):
            return "true" if b else "false"


def _constant_level(c: Const) -> int:
    """How tightly the literal of `c` binds: a negative one like a unary minus, and a rational
    like the division it prints as"""
    match c:
        case RationalConst(value=x) if x.denominator != 1:
            return _LEVEL_OF_DIVISION
        case StringConst() | BoolConst() | UidConst():
            return Precedence.ATOM
        case _:
            return (
                Precedence.UNARY_MINUS
                if const_to_string(c).startswith("-")
                else Precedence.ATOM
            )


_LEVEL_OF_DIVISION = _infix_level("/.") or 0
_LEVEL_OF_EQUALITY = _infix_level("=") or 0
_LEVEL_OF_CONS = _infix_level("::") or 0

# Shared subterms
# ===============

_SHARED_MIN_SIZE = 8
"""The size, in subterms, from which a repeated subterm gets a label"""


def _shared_subterms(terms: Iterable[Term]) -> set[int]:
    """The `id`s of the subterms to label: large, and occurring more than once

    A subterm is shared when several terms hold the same object. Not recursive, and visits each
    object once.
    """
    occurrences: dict[int, int] = {}
    sizes: dict[int, int] = {}
    stack: list[tuple[Term, bool]] = [(t, False) for t in terms]
    while stack:
        t, visited = stack.pop()
        if visited:
            sizes[id(t)] = 1 + sum(sizes[id(u)] for u in t.subterms)
            continue
        occurrences[id(t)] = occurrences.get(id(t), 0) + 1
        if occurrences[id(t)] == 1:
            stack.append((t, True))
            stack.extend((u, False) for u in t.subterms)
    return {i for i, n in occurrences.items() if n > 1 and sizes[i] >= _SHARED_MIN_SIZE}


# Printer
# =======


class TermPrinter:
    """Prints terms and types; override its methods to customise it

    Args:
        width: The number of columns to fit in where possible; everything is on one line
            without it
        type_arguments: If true, print a polymorphic function with the types it is
            used at, e.g. `List.map<int, bool> f xs` instead of `List.map f xs`
        sequences: If false, print only the last term of a sequence, e.g. `c`
            instead of `a; b; c`
        inline_lambdas_with: How to look up a function's definition by uid, e.g.
            `task.db.find_function`. If given, print the parameters and body of an
            anonymous function instead of its name, e.g.
            `List.map (fun x -> x + 1) xs` instead of `List.map $lambda xs`
        sharing: Whether to print a large subterm that occurs several times only once, as
            `(... as #1)`, and as `#1` after that. A term can be exponentially larger
            without it. Repeats inside inlined anonymous functions are not looked for.

    Not thread-safe with `sharing` or `inline_lambdas_with`, as it keeps state while
    printing: use one printer per thread.

    Example:
        ```python
        class Short(TermPrinter):
            def constructor(self, c: AppliedSymbol) -> Doc:
                return text(c.id.short_name.removeprefix("Foo_"))
        ```
    """

    def __init__(
        self,
        *,
        width: int | None = None,
        type_arguments: bool = False,
        sequences: bool = True,
        inline_lambdas_with: Callable[[Uid], FunctionDefinition | None] | None = None,
        sharing: bool = False,
    ) -> None:
        self._width = width
        self._type_arguments = type_arguments
        self._sequences = sequences
        self._inline_lambdas_with = inline_lambdas_with
        self._sharing = sharing
        # State of one printing, set by `to_strings`
        self._shared: set[int] = set()
        self._labels: dict[int, int] = {}
        # What the variables of the anonymous functions being printed stand for, with the
        # bindings that were in place there
        self._bindings: _Bindings = {}

    # Entry points
    # ------------

    def to_string(self, x: Term | Type) -> str:
        """Print a term or a type"""
        if isinstance(x, Type):
            return render(self.type(x, _ARROW), self._width)
        return self.to_strings([x])[0]

    def to_strings(self, terms: Iterable[Term]) -> list[str]:
        """Print several terms, e.g. the constraints of a region

        With `sharing`, a subterm is labelled in the first term that has it, and the ones after
        refer to it.
        """
        terms = list(terms)
        # Restored after, as an override can print something else with the same printer
        outer = self._shared, self._labels, self._bindings
        self._shared = _shared_subterms(terms) if self._sharing else set()
        self._labels, self._bindings = {}, {}
        try:
            return [render(self.term(t, Precedence.ANY), self._width) for t in terms]
        finally:
            self._shared, self._labels, self._bindings = outer

    # Names
    # -----

    def uid(self, id: Uid) -> Doc:
        """A name, short or full as `uid_print_style` says"""
        return text(str(id))

    def var(self, v: Variable) -> Doc:
        """A local variable"""
        return self.uid(v.id)

    def function(self, s: AppliedSymbol) -> Doc:
        """A symbol anywhere but as an infix operator or a unary minus"""
        name = _name_as_value(s.id)
        doc = self.uid(s.id) if name is None else text(name)
        if self._type_arguments and s.type_arguments:
            types = [self.type(t, _ARROW) for t in s.type_arguments]
            return concat(doc, enclosed("<", types, ">", ","))
        return doc

    def operator(self, s: AppliedSymbol) -> Doc:
        """A symbol as an infix operator or a unary minus; this only changes its text"""
        op = _operator_text(s.id)
        return text(UNARY_OPERATORS.get(op, op))

    def constructor(self, c: AppliedSymbol) -> Doc:
        """A constructor, except in lists"""
        name = _name_as_value(c.id)
        return self.uid(c.id) if name is None else text(name)

    def field(self, id: Uid) -> Doc:
        """A record field, or the label of a constructor's argument"""
        return self.uid(id)

    def constant(self, c: Const) -> Doc:
        """A literal"""
        return self.uid(c.uid) if isinstance(c, UidConst) else text(const_to_string(c))

    # Types
    # -----

    def type(self, t: Type, prec: int) -> Doc:
        """A type

        Args:
            t: The type
            prec: 0 anywhere, 1 to put parentheses around `a -> b`, 2 around `a * b` too
        """
        match t:
            case TypeVariable(name=u):
                quote = "" if u.short_name.startswith("'") else "'"
                return concat(text(quote), self.uid(u))
            case ArrowType(domain=a, codomain=b):
                doc = concat(
                    self.type(a, _PRODUCT), text(" ->"), line, self.type(b, _ARROW)
                )
                level = _ARROW
            case TupleType(elements=ts):
                star = concat(text(" *"), line)
                doc = separated((self.type(x, _TYPE_ATOM) for x in ts), star)
                level = _PRODUCT
            case ConstructedType(constructor=c, arguments=ts):
                if not ts:
                    return self.uid(c)
                if len(ts) == 1:
                    return concat(self.type(ts[0], _TYPE_ATOM), text(" "), self.uid(c))
                args = [self.type(x, _ARROW) for x in ts]
                return concat(enclosed("(", args, ")", ","), text(" "), self.uid(c))
        return group(parens(doc) if level < prec else doc)

    # Terms
    # -----

    def term(self, t: Term, prec: int) -> Doc:
        """A term

        Args:
            t: The term
            prec: What the context requires, see `Precedence`; pass it on when printing something else
                in place of `t`
        """
        label: int | None = None
        # The parts of `t` have to be printed in the order they read in, so that a label is
        # defined before it is used
        if self._is_shared(t):
            if (n := self._labels.get(id(t))) is not None:
                return text(f"#{n}")
            label = len(self._labels) + 1
            self._labels[id(t)] = label

        # The document of `t`, and how tightly it binds
        doc: Doc
        level: int = Precedence.ATOM
        match t:
            case Constant(value=c):
                doc, level = self.constant(c), _constant_level(c)
            case Var(var=v):
                if (bound := self._bindings.get(v)) is not None:
                    return self._bound(*bound, prec)
                doc = self.var(v)
            case Symbol(symbol=s):
                if (f := self._lambda(s)) is not None:
                    doc, level = self._fun(f, ()), Precedence.ANY
                else:
                    doc = self.function(s)
            case If(condition=c, then_branch=a, else_branch=b):
                doc = group(
                    concat(
                        self._branch("if ", c),
                        line,
                        self._branch("then ", a),
                        line,
                        self._branch("else ", b),
                    )
                )
                level = Precedence.BRANCH
            case Apply(function=u, arguments=args) if not args:
                doc, level = (
                    self.term(u, prec if label is None else Precedence.ANY),
                    Precedence.ATOM,
                )
            case Apply(function=Symbol(symbol=s), arguments=args):
                if (f := self._lambda(s)) is not None and len(args) < len(f.arguments):
                    doc, level = self._fun(f, args), Precedence.ANY
                elif (
                    len(args) == 2
                    and (l := _infix_level(_operator_text(s.id))) is not None
                ):
                    doc, level = self._infix(t, s, l), l
                elif len(args) == 1 and _operator_text(s.id) in UNARY_OPERATORS:
                    width = len(UNARY_OPERATORS[_operator_text(s.id)])
                    operand = nest(width, self.term(args[0], Precedence.APPLICATION))
                    doc, level = (
                        concat(self.operator(s), operand),
                        Precedence.UNARY_MINUS,
                    )
                else:
                    xs = [concat(line, self.term(a, Precedence.ATOM)) for a in args]
                    doc = group(concat(self.function(s), nest(2, concat(*xs))))
                    level = Precedence.APPLICATION
            case Apply(function=f, arguments=args):
                head = self.term(f, Precedence.ATOM)
                xs = [concat(line, self.term(a, Precedence.ATOM)) for a in args]
                doc = group(concat(head, nest(2, concat(*xs))))
                level = Precedence.APPLICATION
            case Construct(constructor=c, arguments=args) if not args:
                doc = self.constructor(c)
            case Construct(constructor=c, arguments=args) if (
                _is(c, "::") and len(args) == 2
            ):
                doc, level = self._list(t)
            case Construct(constructor=c, arguments=args, labels=None):
                if len(args) == 1:
                    argument = nest(
                        2, concat(line, self.term(args[0], Precedence.ATOM))
                    )
                else:
                    xs = [self.term(a, Precedence.ELEMENT) for a in args]
                    argument = concat(text(" "), enclosed("(", xs, ")", ","))
                doc = group(concat(self.constructor(c), argument))
                level = Precedence.APPLICATION
            case Construct(constructor=c, arguments=args, labels=labels):
                assert labels is not None
                rows = [self._row(l, a) for l, a in zip(labels, args)]
                fields = enclosed("{", rows, "}", ";", space=" ")
                doc = concat(self.constructor(c), text(" "), fields)
                level = Precedence.APPLICATION
            case Destruct(constructor=c, index=i, term=u):
                if (name := _destructor(c, i)) is not None:
                    argument = nest(2, concat(line, self.term(u, Precedence.ATOM)))
                    doc = group(concat(text(name), argument))
                else:
                    xs = [
                        self.constructor(c),
                        text(str(i)),
                        self.term(u, Precedence.ELEMENT),
                    ]
                    doc = enclosed("Destruct(", xs, ")", ",")
                level = Precedence.APPLICATION
            case IsA(constructor=c, term=u):
                if _is(c, "::") or _is(c, "[]"):
                    level = _LEVEL_OF_EQUALITY
                    op = " = []" if _is(c, "[]") else " <> []"
                    doc = concat(self.term(u, level), text(op))
                else:
                    xs = [self.constructor(c), self.term(u, Precedence.ELEMENT)]
                    doc, level = enclosed("Is_a(", xs, ")", ","), Precedence.APPLICATION
            case Tuple(elements=ts):
                xs = [self.term(u, Precedence.ELEMENT) for u in ts]
                doc = enclosed("(", xs, ")", ",")
            case Field(field=f, term=u):
                doc = concat(self.term(u, Precedence.ATOM), text("."), self.field(f.id))
            case TupleField(index=i, term=u):
                doc = concat(self.term(u, Precedence.ATOM), text(f".{i}"))
            case Record(rows=rs, rest=rest):
                head = None if rest is None else self.term(rest, Precedence.ATOM)
                rows = [self._row(f.id, u) for f, u in rs]
                if head is not None:
                    head = concat(head, text(" with"), line)
                    rows = [concat(head, separated(rows, concat(text(";"), line)))]
                doc = enclosed("{", rows, "}", ";", space=" ") if rows else text("{}")
            case Case(scrutinee=u, cases=cases, default=default):
                # Not printed as a `match`, as the cases bind no variables
                head = self.term(u, Precedence.ELEMENT)
                arms: list[Doc] = []
                for c, rhs in cases:
                    arm = [self.constructor(c), self.term(rhs, Precedence.ELEMENT)]
                    arms.append(enclosed("(", arm, ")", ","))
                xs = [head, enclosed("[", arms, "]", ";")]
                if default is not None:
                    xs.append(self.term(default, Precedence.ELEMENT))
                doc, level = enclosed("Case(", xs, ")", ","), Precedence.APPLICATION
            case Sequence(prefix=ts, last=u):
                if self._sequences and ts:
                    xs = [self.term(x, Precedence.BRANCH) for x in ts]
                    xs.append(self.term(u, Precedence.ANY))
                    doc = group(separated(xs, concat(text(";"), line)))
                    level = Precedence.ANY
                else:
                    doc = self.term(u, prec if label is None else Precedence.ANY)
            case _:
                assert_never(t)

        if label is not None:
            return parens(concat(doc, text(f" as #{label}")))
        return parens(doc) if level < prec else doc

    def _is_shared(self, t: Term) -> bool:
        """Whether to label `t`"""
        # Not where captured variables stand for something: `t` can print differently elsewhere
        return not self._bindings and id(t) in self._shared

    def _branch(self, keyword: str, t: Term) -> Doc:
        """The condition or a branch of an `if`, after its keyword"""
        # A sequence is in parentheses, and its lines are indented to be inside them. Others are
        # not, as nested `if`s would go further to the right with each level.
        in_parens = isinstance(t, Sequence) and self._sequences and t.prefix
        indent = len(keyword) if in_parens else 2
        return concat(text(keyword), nest(indent, self.term(t, Precedence.BRANCH)))

    def _row(self, name: Uid, value: Term) -> Doc:
        """`name = value`, in a record"""
        x = nest(2, concat(line, self.term(value, Precedence.BRANCH)))
        return group(concat(self.field(name), text(" ="), x))

    def _infix(self, t: Apply, s: AppliedSymbol, level: int) -> Doc:
        """`a op b`; a chain of `&&` or of `||` is printed flat, as both are associative"""
        op = _operator_text(s.id)
        a, b = t.arguments
        left, right = _operands_prec(level)
        if op not in ("&&", "||"):
            xs = [self.term(a, left), self.term(b, right)]
        else:
            xs: list[Doc] = []
            # In a loop, as chains can be longer than the stack is deep
            stack = [b, a]
            while stack:
                match u := stack.pop():
                    case Apply(function=Symbol(symbol=s1), arguments=(a, b)) if (
                        s1.id == s.id and not self._is_shared(u)
                    ):
                        stack += [b, a]
                    case _:
                        xs.append(self.term(u, level + 1))
        return _infix_chain(xs, self.operator(s), len(op))

    def _list(self, t: Construct) -> tuple[Doc, int]:
        """`[a; b]`, or `a :: b :: rest` if the list does not end in `[]`"""
        items = [t.arguments[0]]
        rest = t.arguments[1]
        # In a loop, as lists can be longer than the stack is deep
        while (
            isinstance(rest, Construct)
            and _is(rest.constructor, "::")
            and len(rest.arguments) == 2
            and not self._is_shared(rest)
        ):
            items.append(rest.arguments[0])
            rest = rest.arguments[1]
        if isinstance(rest, Construct) and _is(rest.constructor, "[]"):
            xs = [self.term(x, Precedence.BRANCH) for x in items]
            return enclosed("[", xs, "]", ";"), Precedence.ATOM
        left, right = _operands_prec(_LEVEL_OF_CONS)
        xs = [*(self.term(x, left) for x in items), self.term(rest, right)]
        return _infix_chain(xs, text("::"), 2), _LEVEL_OF_CONS

    # Anonymous functions
    # -------------------
    # They are lifted to functions of their own, which take the variables they capture as their
    # first arguments: `fun x -> x + k` is `$lambda k`, with `$lambda k x = x + k`.

    def _lambda(self, s: AppliedSymbol) -> FunctionDefinition | None:
        """The definition of `s`, if it is an anonymous function to print as such"""
        if self._inline_lambdas_with is None:
            return None
        f = self._inline_lambdas_with(s.id)
        if f is None or not f.arguments:
            return None
        match f.kind:
            case DefinedFunctionKind(from_lambda=True):
                return f
            case _:
                return None

    def _fun(self, f: FunctionDefinition, captured: tuple[Term, ...]) -> Doc:
        """`fun x -> body`, for `f` applied to the variables it captures"""
        outer = self._bindings
        params = f.arguments[len(captured) :]
        names = [concat(text(" "), self.var(v)) for v in params]
        self._bindings = {v: (u, outer) for v, u in zip(f.arguments, captured)}
        try:
            body = nest(2, concat(line, self.term(f.body, Precedence.ANY)))
        finally:
            self._bindings = outer
        return group(concat(text("fun"), *names, text(" ->"), body))

    def _bound(self, t: Term, bindings: _Bindings, prec: int) -> Doc:
        """The term a captured variable stands for"""
        outer = self._bindings
        self._bindings = bindings
        try:
            return self.term(t, prec)
        finally:
            self._bindings = outer


type _Bindings = dict[Variable, tuple[Term, _Bindings]]


def _is(c: AppliedSymbol, name: str) -> bool:
    return c.id.short_name == name


def _destructor(c: AppliedSymbol, index: int) -> str | None:
    """The function that reads the `index`-th argument of `c`, if IML has one"""
    match c.id.short_name, index:
        case "Some", 0:
            return "Option.get"
        case "::", 0:
            return "List.hd"
        case "::", 1:
            return "List.tl"
        case _:
            return None


# Conveniences
# ==========================

default_printer = TermPrinter()


def pprint(x: Term | Type, *, width: int = 80) -> None:
    """Print a term or a type to the standard output, on several lines if it is wide

    Use a `TermPrinter` for other options or to get a string.
    """
    print(TermPrinter(width=width).to_string(x))
