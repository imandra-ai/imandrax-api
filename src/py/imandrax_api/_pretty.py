"""A pretty printer layout engine.

A small language of documents, and a renderer that fits them into a width

The core of Lindig's "Strictly Pretty", a version of Wadler's "A prettier printer" for
strict languages.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

# Documents
# =========


type Doc = Text | LineOr | Concat | Nest | Group


@dataclass(slots=True, frozen=True)
class Text:
    content: str
    width: int


@dataclass(slots=True, frozen=True)
class LineOr:
    flat: str


@dataclass(slots=True, frozen=True)
class Concat:
    docs: tuple[Doc, ...]


@dataclass(slots=True, frozen=True)
class Nest:
    indent: int
    doc: Doc


@dataclass(slots=True, frozen=True)
class Group:
    doc: Doc


def text(content: str, width: int | None = None) -> Doc:
    """Text without newlines

    Args:
        content: The text
        width: Its visible width, if it is not its length, e.g. for text with markup

    Raises:
        ValueError: if the text has a newline, which would break the layout around it
    """
    if "\n" in content:
        raise ValueError("text cannot have newlines; use `line` instead")
    return Text(content, len(content) if width is None else width)


def line_or(flat: str) -> Doc:
    """A newline, or `flat` when the group around it is on one line"""
    return LineOr(flat)


line: Doc = LineOr(" ")
"""A newline, or a space when the group around it is on one line"""

softline: Doc = LineOr("")
"""A newline, or nothing when the group around it is on one line"""


def concat(*docs: Doc) -> Doc:
    """Documents one after another"""
    return Concat(docs)


def nest(indent: int, doc: Doc) -> Doc:
    """`doc`, with its newlines indented by `indent` more spaces"""
    return Nest(indent, doc)


def group(doc: Doc) -> Doc:
    """`doc` on one line if it fits, else with its own breaks as newlines

    The groups inside `doc` are then laid out on their own.
    """
    return Group(doc)


# Helpers
# =======


def parens(doc: Doc) -> Doc:
    """`(doc)`"""
    return concat(text("("), nest(1, doc), text(")"))


def separated(docs: Iterable[Doc], separator: Doc) -> Doc:
    """`docs` with `separator` between them"""
    parts: list[Doc] = []
    for d in docs:
        if parts:
            parts.append(separator)
        parts.append(d)
    return Concat(tuple(parts))


def enclosed(
    left: str, docs: Iterable[Doc], right: str, separator: str, space: str = ""
) -> Doc:
    """`docs` between delimiters: on one line, or one per line

    Args:
        left: The opening delimiter
        docs: The documents
        right: The closing delimiter
        separator: What ends each document but the last, e.g. `","`
        space: What goes inside the delimiters when on one line
    """
    return group(
        concat(
            text(left),
            nest(
                2,
                concat(line_or(space), separated(docs, concat(text(separator), line))),
            ),
            line_or(space),
            text(right),
        )
    )


# Layout
# =========


def _fits(remaining: int, doc: Doc, rest: list[tuple[int, bool, Doc]]) -> bool:
    """Whether `doc` on one line, with what follows it up to the next possible newline, fits"""
    stack: list[tuple[bool, Doc]] = [(True, doc)]
    next_rest = len(rest)
    while remaining >= 0:
        if not stack:
            if next_rest == 0:
                return True
            next_rest -= 1
            _, flat, d = rest[next_rest]
        else:
            flat, d = stack.pop()
        match d:
            case Text(width=w):
                remaining -= w
            case LineOr(flat=s):
                if not flat:
                    return True
                remaining -= len(s)
            case Concat(docs=ds):
                stack.extend((flat, x) for x in reversed(ds))
            case Nest(doc=x) | Group(doc=x):
                stack.append((flat, x))
    return False


def render(doc: Doc, width: int | None = None) -> str:
    """The text of `doc`, fit into `width` columns where its breaks allow it

    Without a width, everything is on one line.
    """
    out: list[str] = []
    column = 0
    # Documents left to print, last one first, with their indentation and whether they are in a
    # group that is on one line. Not recursive, so that deep documents don't hit the stack limit.
    stack: list[tuple[int, bool, Doc]] = [(0, width is None, doc)]
    while stack:
        indent, flat, d = stack.pop()
        match d:
            case Text(content=s, width=w):
                out.append(s)
                column += w
            case LineOr(flat=s):
                if flat:
                    out.append(s)
                    column += len(s)
                else:
                    out.append("\n" + " " * indent)
                    column = indent
            case Concat(docs=ds):
                stack.extend((indent, flat, x) for x in reversed(ds))
            case Nest(indent=n, doc=x):
                stack.append((indent + n, flat, x))
            case Group(doc=x):
                fits = flat or width is None or _fits(width - column, x, stack)
                stack.append((indent, fits, x))
    return "".join(out)
