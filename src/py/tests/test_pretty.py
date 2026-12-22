"""The layout engine of the printers"""

# ai-disclosure: autonomous

import pytest

from imandrax_api._pretty import concat, group, line, nest, render, softline, text


def test_counts_what_follows_a_group() -> None:
    doc = concat(group(concat(text("aaaa"), line, text("bbbb"))), text(")))"))
    assert render(doc, 12) == "aaaa bbbb)))"
    assert render(doc, 11) == "aaaa\nbbbb)))"
    # What follows only counts up to the next place the line can break
    rest = concat(doc, group(concat(softline, text("cccc"))))
    assert render(rest, 12) == "aaaa bbbb)))\ncccc"


def test_indentation() -> None:
    doc = group(concat(text("f"), nest(2, concat(line, text("x"), line, text("y")))))
    assert render(doc, 3) == "f\n  x\n  y"
    assert render(doc) == "f x y"


def test_markup_does_not_count_towards_the_width() -> None:
    a = text("<b>a</b>", width=1)
    doc = group(concat(a, line, a))
    assert render(doc, 3) == "<b>a</b> <b>a</b>"


def test_text_has_no_newlines() -> None:
    with pytest.raises(ValueError):
        text("a\nb")
