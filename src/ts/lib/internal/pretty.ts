// A pretty printer layout engine: a small language of documents, and a renderer that fits them
// into a width.
//
// The core of Lindig's "Strictly Pretty", a version of Wadler's "A prettier printer" for strict
// languages. `../mir_printer.ts` re-exports what users need.

/*
Documents
=========
*/

/** Text, with the places where it can break into lines */
export type Doc =
  | { readonly kind: "text"; readonly content: string; readonly width: number }
  | { readonly kind: "lineOr"; readonly flat: string }
  | { readonly kind: "concat"; readonly docs: readonly Doc[] }
  | { readonly kind: "nest"; readonly indent: number; readonly doc: Doc }
  | { readonly kind: "group"; readonly doc: Doc };

/**
 * Text without newlines
 *
 * `width` is its visible width, if it is not its length, e.g. for text with markup.
 *
 * @throws RangeError if the text has a newline, which would break the layout around it
 */
export function text(content: string, width: number = content.length): Doc {
  if (content.includes("\n")) {
    throw new RangeError("text cannot have newlines; use `line` instead");
  }
  return { kind: "text", content, width };
}

/** A newline, or `flat` when the group around it is on one line */
export function lineOr(flat: string): Doc {
  return { kind: "lineOr", flat };
}

/** A newline, or a space when the group around it is on one line */
export const line: Doc = lineOr(" ");

/** A newline, or nothing when the group around it is on one line */
export const softline: Doc = lineOr("");

/** Documents one after another */
export function concat(...docs: readonly Doc[]): Doc {
  return { kind: "concat", docs };
}

/** `doc`, with its newlines indented by `indent` more spaces */
export function nest(indent: number, doc: Doc): Doc {
  return { kind: "nest", indent, doc };
}

/**
 * `doc` on one line if it fits, else with its own breaks as newlines
 *
 * The groups inside `doc` are then laid out on their own.
 */
export function group(doc: Doc): Doc {
  return { kind: "group", doc };
}

/*
Helpers
=======
*/

/** `(doc)` */
export function parens(doc: Doc): Doc {
  return concat(text("("), nest(1, doc), text(")"));
}

/** `docs` with `separator` between them */
export function separated(docs: Iterable<Doc>, separator: Doc): Doc {
  const parts: Doc[] = [];
  for (const d of docs) {
    if (parts.length > 0) {
      parts.push(separator);
    }
    parts.push(d);
  }
  return { kind: "concat", docs: parts };
}

/**
 * `docs` between the delimiters `left` and `right`: on one line, or one per line
 *
 * `separator` ends each document but the last, e.g. `","`, and `space` goes inside the delimiters
 * when on one line.
 */
export function enclosed(
  left: string,
  docs: Iterable<Doc>,
  right: string,
  separator: string,
  space: string = "",
): Doc {
  return group(
    concat(
      text(left),
      nest(2, concat(lineOr(space), separated(docs, concat(text(separator), line)))),
      lineOr(space),
      text(right),
    ),
  );
}

/*
Layout
======
*/

/** A document left to print, its indentation, and whether it is in a group that is on one line */
interface Item {
  readonly indent: number;
  readonly flat: boolean;
  readonly doc: Doc;
}

/** Whether `doc` on one line, with what follows it up to the next possible newline, fits */
function fits(remaining: number, doc: Doc, rest: readonly Item[]): boolean {
  const stack: { readonly flat: boolean; readonly doc: Doc }[] = [{ flat: true, doc }];
  let nextRest = rest.length;
  while (remaining >= 0) {
    let item = stack.pop();
    if (item === undefined) {
      if (nextRest === 0) return true;
      nextRest -= 1;
      item = rest[nextRest]!;
    }
    const { flat, doc: d } = item;
    switch (d.kind) {
      case "text":
        remaining -= d.width;
        break;
      case "lineOr":
        if (!flat) return true;
        remaining -= d.flat.length;
        break;
      case "concat":
        for (let i = d.docs.length - 1; i >= 0; i--) {
          stack.push({ flat, doc: d.docs[i]! });
        }
        break;
      case "nest":
      case "group":
        stack.push({ flat, doc: d.doc });
        break;
    }
  }
  return false;
}

/**
 * The text of `doc`, fit into `width` columns where its breaks allow it
 *
 * Without a width, everything is on one line.
 */
export function render(doc: Doc, width?: number): string {
  const out: string[] = [];
  let column = 0;
  // Last one first. Not recursive, so that deep documents don't overflow the call stack.
  const stack: Item[] = [{ indent: 0, flat: width === undefined, doc }];
  for (let item = stack.pop(); item !== undefined; item = stack.pop()) {
    const { indent, flat, doc: d } = item;
    switch (d.kind) {
      case "text":
        out.push(d.content);
        column += d.width;
        break;
      case "lineOr":
        if (flat) {
          out.push(d.flat);
          column += d.flat.length;
        } else {
          out.push("\n" + " ".repeat(indent));
          column = indent;
        }
        break;
      case "concat":
        for (let i = d.docs.length - 1; i >= 0; i--) {
          stack.push({ indent, flat, doc: d.docs[i]! });
        }
        break;
      case "nest":
        stack.push({ indent: indent + d.indent, flat, doc: d.doc });
        break;
      case "group":
        stack.push({
          indent,
          flat: flat || width === undefined || fits(width - column, d.doc, stack),
          doc: d.doc,
        });
        break;
    }
  }
  return out.join("");
}
