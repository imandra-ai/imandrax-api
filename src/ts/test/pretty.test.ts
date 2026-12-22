// ai-disclosure: autonomous

import { describe, expect, test } from "vitest";

import { concat, group, line, nest, render, softline, text } from "../lib/internal/pretty.js";

describe("layout", () => {
  test("what follows a group counts, up to the next place the line can break", () => {
    const doc = concat(group(concat(text("aaaa"), line, text("bbbb"))), text(")))"));
    expect(render(doc, 12)).toBe("aaaa bbbb)))");
    expect(render(doc, 11)).toBe("aaaa\nbbbb)))");
    const more = concat(doc, group(concat(softline, text("cccc"))));
    expect(render(more, 12)).toBe("aaaa bbbb)))\ncccc");
  });

  test("indentation", () => {
    const doc = group(concat(text("f"), nest(2, concat(line, text("x"), line, text("y")))));
    expect(render(doc, 3)).toBe("f\n  x\n  y");
    expect(render(doc)).toBe("f x y");
  });

  test("markup does not count towards the width", () => {
    const a = text("<b>a</b>", 1);
    expect(render(group(concat(a, line, a)), 3)).toBe("<b>a</b> <b>a</b>");
  });

  test("text has no newlines", () => {
    expect(() => text("a\nb")).toThrow(RangeError);
  });
});
