/** The term printer, against 6.1 of `docs/dev-language-api.md` */

// ai-disclosure: autonomous

import fc from "fast-check";
import { describe, expect, test } from "vitest";

import {
  type AppliedSymbol,
  DefinedFunctionKind,
  FunctionDefinition,
  type Term,
  Uid,
  Variable,
  constOfLib,
  termOfLib,
  typeOfLib,
  uidMap,
} from "../lib/internal/mir.js";
import { INFIX_OPERATORS } from "../lib/internal/pp_operator_data.js";
import { type Doc, Precedence, TermPrinter, concat, text } from "../lib/mir_printer.js";
import * as lib from "../lib/raw/types.js";
import { withUidStyle } from "../lib/uid_print_style.js";

/*
Building raw terms
==================
*/

type RawTerm = lib.Mir_Term;
type RawType = lib.Mir_Type;

const uid = (name: string) => new lib.Uid(name, new lib.Uid_view_Persistent());
/** A uid with a content hash, which prints as `name/AA` */
const hashedUid = (name: string) =>
  new lib.Uid(name, new lib.Uid_view_Cname(new lib.Cname_t_(name, new Uint8Array(1), true)));

const ty = (name: string, ...args: RawType[]): RawType =>
  new lib.Mir_Type(new lib.Ty_view_view_Constr([uid(name), args]));
const tyvar = (name: string): RawType => new lib.Mir_Type(new lib.Ty_view_view_Var(uid(name)));
const arrow = (a: RawType, b: RawType): RawType =>
  new lib.Mir_Type(new lib.Ty_view_view_Arrow([null, a, b]));
const product = (...ts: RawType[]): RawType => new lib.Mir_Type(new lib.Ty_view_view_Tuple(ts));

const T = ty("t");

function appliedSym(id: string | lib.Uid, types: RawType[] = []): lib.Mir_Applied_symbol {
  const typed = new lib.Common_Typed_symbol_t_poly(
    typeof id === "string" ? uid(id) : id,
    new lib.Common_Type_schema_t_poly([], T),
  );
  return new lib.Common_Applied_symbol_t_poly(typed, types, T);
}

const term = (view: lib.Mir_Term_view<RawTerm, RawType>): RawTerm =>
  new lib.Mir_Term(view, T, undefined);
const constant = (c: lib.Const) => term(new lib.Mir_Term_view_Const(c));
const int = (n: bigint) => constant(new lib.Const_Const_z(n));
const real = (n: bigint, d: bigint) => constant(new lib.Const_Const_q([n, d]));
const rawVar = (name: string) => new lib.Common_Var_t_poly(uid(name), T);
const v = (name: string) => term(new lib.Mir_Term_view_Var(rawVar(name)));
const sym = (name: string | lib.Uid) => term(new lib.Mir_Term_view_Sym(appliedSym(name)));
const app = (f: string | RawTerm, ...args: RawTerm[]) =>
  term(new lib.Mir_Term_view_Apply(typeof f === "string" ? sym(f) : f, args));
const ite = (c: RawTerm, a: RawTerm, b: RawTerm) => term(new lib.Mir_Term_view_If([c, a, b]));
const seq = (prefix: RawTerm[], last: RawTerm) =>
  term(new lib.Mir_Term_view_Sequence([prefix, last]));
const tuple = (...ts: RawTerm[]) => term(new lib.Mir_Term_view_Tuple(ts));
const con = (c: string, ...args: RawTerm[]) =>
  term(new lib.Mir_Term_view_Construct(appliedSym(c), args, undefined));
const labelled = (c: string, fields: Record<string, RawTerm>) =>
  term(
    new lib.Mir_Term_view_Construct(
      appliedSym(c),
      Object.values(fields),
      Object.keys(fields).map(uid),
    ),
  );
const list = (...ts: RawTerm[]) => ts.reduceRight((l, t) => con("::", t, l), con("[]"));
const destruct = (c: string, i: bigint, t: RawTerm) =>
  term(new lib.Mir_Term_view_Destruct(appliedSym(c), i, t));
const isA = (c: string, t: RawTerm) => term(new lib.Mir_Term_view_Is_a(appliedSym(c), t));
const field = (t: RawTerm, f: string) => term(new lib.Mir_Term_view_Field(appliedSym(f), t));
const tupleField = (t: RawTerm, i: bigint) => term(new lib.Mir_Term_view_Tuple_field(i, t));
const record = (fields: Record<string, RawTerm>, rest?: RawTerm) =>
  term(
    new lib.Mir_Term_view_Record(
      Object.entries(fields).map(([f, t]) => [appliedSym(f), t]),
      rest,
    ),
  );
const cases = (u: RawTerm, arms: Record<string, RawTerm>, otherwise?: RawTerm) =>
  term(
    new lib.Mir_Term_view_Case(
      u,
      Object.entries(arms).map(([c, t]) => [appliedSym(c), t]),
      otherwise,
    ),
  );

const [a, b, c, d] = [v("a"), v("b"), v("c"), v("d")];
const [x, y, z] = [v("x"), v("y"), v("z")];
const [l, r] = [v("l"), v("r")];

const print = (t: RawTerm) => `${termOfLib(t)}`;

/*
Terms
=====
*/

describe("terms", () => {
  test.each<[RawTerm, string]>([
    [int(-1n), "-1"],
    [constant(new lib.Const_Const_bool(true)), "true"],
    [real(3n, 1n), "3.0"],
    [real(-1n, 2n), "-1.0 /. 2.0"],
    [constant(new lib.Const_Const_uid(uid("u"))), "u"],
    [
      constant(new lib.Const_Const_string('a"b\\\n\t\r\u0001\u007fé')),
      '"a\\"b\\\\\\n\\t\\r\\001\\127é"',
    ],
  ])("constant %#: %s", (t, expected) => {
    expect(print(t)).toBe(expected);
  });

  test.each([
    [1, "1.0"],
    [0.0001, "0.0001"],
    [0.00001, "1e-05"],
    [1.5e-7, "1.5e-07"],
    [1e15, "1000000000000000.0"],
    [1e16, "1e+16"],
    [123456789012345680, "1.2345678901234568e+17"],
    [-1.25e300, "-1.25e+300"],
    [-0, "-0.0"],
    [Infinity, "inf"],
    [-Infinity, "-inf"],
    [NaN, "nan"],
  ])("float %d", (n, expected) => {
    expect(`${constOfLib(new lib.Const_Const_float(n))}`).toBe(expected);
  });

  test("a float reads back as the same float", () => {
    fc.assert(
      fc.property(fc.double({ noNaN: true, noDefaultInfinity: true }), (n) => {
        const s = `${constOfLib(new lib.Const_Const_float(n))}`;
        expect(Number(s)).toBe(n);
        expect(s).toMatch(/^-?\d+(\.\d+|(\.\d+)?e[+-]\d\d+)$/);
      }),
    );
  });

  test.each<[RawTerm, string]>([
    [app("f", int(-1n), x), "f (-1) x"],
    [app("f", app("g", x)), "f (g x)"],
    [app("f"), "f"],
    [app(app("f", x), y), "(f x) y"],
    [app(field(r, "g"), y), "r.g y"],
    [ite(a, seq([b], c), ite(d, x, y)), "if a then (b; c) else if d then x else y"],
    [field(ite(a, b, c), "f"), "(if a then b else c).f"],
    [field(field(r, "a"), "b"), "r.a.b"],
    [tupleField(app("f", x), 1n), "(f x).1"],
    [tuple(ite(a, b, c), tuple(x, y)), "((if a then b else c), (x, y))"],
    [seq([seq([a], b), c], d), "(a; b); c; d"],
    [con("C"), "C"],
    [con("Some", con("Some", x)), "Some (Some x)"],
    [con("C", app("f", x), y), "C (f x, y)"],
    [labelled("C", { a: x, b: seq([a], b) }), "C { a = x; b = (a; b) }"],
    [app("f", labelled("C", { a: x })), "f (C { a = x })"],
    [record({ a: x, b: y }), "{ a = x; b = y }"],
    [record({ a: x }, app("f", r)), "{ (f r) with a = x }"],
    [list(), "[]"],
    [list(x, ite(a, b, c)), "[x; if a then b else c]"],
    [con("::", x, con("::", y, l)), "x :: y :: l"],
    [con("::", con("::", x, l), l), "(x :: l) :: l"],
    [destruct("Some", 0n, app("f", x)), "Option.get (f x)"],
    [destruct("::", 0n, destruct("::", 1n, l)), "List.hd (List.tl l)"],
    [destruct("C", 1n, x), "Destruct(C, 1, x)"],
    [isA("::", app("f", x)), "f x <> []"],
    [app("not", isA("[]", x)), "not (x = [])"],
    [app("not", isA("C", x)), "not (Is_a(C, x))"],
    [cases(x, { "::": a, C: b }, c), "Case(x, [((::), a); (C, b)], c)"],
    [cases(x, { C: a }), "Case(x, [(C, a)])"],
  ])("form %#", (t, expected) => {
    expect(print(t)).toBe(expected);
  });

  test("long lists and chains do not overflow the stack", () => {
    const n = 5000;
    let [xs, left, right] = [list(), x, x];
    for (let i = 0; i < n; i++) {
      xs = con("::", x, xs);
      left = app("&&", left, x);
      right = app("||", x, right);
      // Converting a lib term is recursive, but remembers what it has converted
      termOfLib(xs);
      termOfLib(left);
      termOfLib(right);
    }
    const repeated = (separator: string, k: number) => Array(k).fill("x").join(separator);
    expect(print(xs)).toBe(`[${repeated("; ", n)}]`);
    expect(print(left)).toBe(repeated(" && ", n + 1));
    expect(print(right)).toBe(repeated(" || ", n + 1));
  });
});

/*
Operators
=========
*/

describe("operators", () => {
  test.each<[RawTerm, string]>([
    [app("*", app("+", x, y), z), "(x + y) * z"],
    [app("+", app("*", x, y), z), "x * y + z"],
    [app("-", x, app("-", y, z)), "x - (y - z)"],
    [app("**", app("**", x, y), z), "(x ** y) ** z"],
    [app("mod", app("/", x, y), z), "x / y mod z"],
    [app("implies", app("implies", a, b), app("||", c, d)), "(a ==> b) ==> c || d"],
    [app("explies", app("explies", a, b), c), "a <== b <== c"],
    [app("iff", app("iff", a, b), c), "(a <==> b) <==> c"],
    [app("iff", a, app("iff", b, c)), "a <==> (b <==> c)"],
    [app("&&", app("&&", a, b), app("&&", c, app("||", x, y))), "a && b && c && (x || y)"],
    [app("~-", app("f", x)), "-f x"],
    [app("~-", app("~-", x)), "-(-x)"],
    [app("~-.", app("+.", x, y)), "-.(x +. y)"],
    [app("*.", x, real(1n, 2n)), "x *. (1.0 /. 2.0)"],
    [app("+", x), "(+) x"],
    [app("f", sym("*"), sym("mod"), sym("implies")), "f ( * ) (mod) (==>)"],
    [app("Real.<", x, y), "Real.(<) x y"],
    [app("Été.+.", x, y), "Été.(+.) x y"],
    [app("let*", x, y), "( let* ) x y"],
    [app("M.and+", x, y), "M.(and+) x y"],
    [app("letter", x, y), "letter x y"],
    [app("+!", app("*!", x, y), x), "x *! y +! x"],
    [app("List.map", sym("f"), l), "List.map f l"],
  ])("%#", (t, expected) => {
    expect(print(t)).toBe(expected);
  });

  test.each([
    ["@", "(@/AA) x y", "x @ y"],
    ["Real.<", "Real.(</AA) x y", "Real.(<) x y"],
    ["explies", "explies/AA x y", "x <== y"],
  ])("%s is infix only if it prints without a hash", (name, full, short) => {
    const t = app(sym(hashedUid(name)), x, y);
    expect(print(t)).toBe(full);
    expect(withUidStyle("short", () => print(t))).toBe(short);
  });

  // `a op1 b op2 c` with each nesting has its parentheses exactly when they are needed: only the
  // nesting that the levels and associativity give prints without them
  const ops = INFIX_OPERATORS.map((level, i) => ({
    ...level,
    i,
    op: level.names.find((n) => n !== "or" && n !== "&") ?? level.prefixes[0]!,
  }));
  const infix = (op: string, s: RawTerm, t: RawTerm) =>
    op === "::" ? con(op, s, t) : app(op, s, t);
  test.each(ops.flatMap((p) => ops.map((q) => [p.op, q.op, p, q] as const)))(
    "nesting %s and %s",
    (p, q, { i, associativity }, { i: j }) => {
      const flat = `x ${p} y ${q} z`;
      const chain = p === q && (p === "&&" || p === "||");
      const leftBare = i < j || (i === j && associativity === "left") || chain;
      const rightBare = i > j || (i === j && associativity === "right");
      expect(print(infix(q, infix(p, x, y), z))).toBe(leftBare ? flat : `(x ${p} y) ${q} z`);
      expect(print(infix(p, x, infix(q, y, z)))).toBe(rightBare ? flat : `x ${p} (y ${q} z)`);
    },
  );
});

/*
Types
=====
*/

test.each<[RawType, string]>([
  [arrow(tyvar("a"), arrow(tyvar("'b"), ty("int"))), "'a -> 'b -> int"],
  [arrow(arrow(ty("a"), ty("b")), ty("c")), "(a -> b) -> c"],
  [arrow(product(ty("a"), ty("b")), ty("c")), "a * b -> c"],
  [product(product(ty("a"), ty("b")), arrow(ty("c"), ty("d"))), "(a * b) * (c -> d)"],
  [ty("list", ty("option", ty("int"))), "int option list"],
  [ty("list", product(ty("a"), ty("b"))), "(a * b) list"],
  [ty("t", arrow(ty("a"), ty("b")), ty("c")), "(a -> b, c) t"],
])("type %#", (t, expected) => {
  expect(`${typeOfLib(t)}`).toBe(expected);
});

/*
Options
=======
*/

/** `f`, applied to `t` eight times: large enough to get a label */
const big = (t: RawTerm) => app("f", ...Array<RawTerm>(8).fill(t));
const BIG = "f x x x x x x x x";

function lambda(name: string, params: string[], body: RawTerm): FunctionDefinition {
  // Only what the printer reads
  return Object.assign(Object.create(FunctionDefinition.prototype) as object, {
    name: new Uid(uid(name)),
    arguments: params.map((p) => Variable.ofLib(rawVar(p))),
    body: termOfLib(body),
    kind: new DefinedFunctionKind(
      false,
      true,
      new lib.Common_Fun_def_fun_kind_Fun_defined(false, true),
    ),
  }) as unknown as FunctionDefinition;
}

describe("options", () => {
  test("a width only changes whitespace", () => {
    const t = termOfLib(record({ a: list(int(1n), int(2n)), b: x }));
    expect(new TermPrinter({ width: 14 }).format(t)).toBe("{\n  a = [1; 2];\n  b = x\n}");
    const words = (s: string) => s.split(/\s+/);
    for (let width = 1; width < 30; width++) {
      const printed = new TermPrinter({ width }).format(t);
      // `[1; 2]` can also break inside its brackets, where it has no space
      expect(words(printed).join("")).toBe(words(`${t}`).join(""));
    }
  });

  test("lines inside an operand are indented by the operator before it", () => {
    const print = (width: number, t: RawTerm) => new TermPrinter({ width }).format(termOfLib(t));
    const t = ite(b, v("xxxx"), v("yyyy"));
    expect(print(16, app("&&", a, ite(b, app("f", x), app("g", x))))).toBe(
      "a\n&& (if b\n    then f x\n    else g x)",
    );
    expect(print(12, app("+", t, z))).toBe("(if b\n then xxxx\n else yyyy)\n+ z");
    expect(print(12, app("~-.", t))).toBe("-.(if b\n   then xxxx\n   else yyyy)");
    expect(print(16, con("::", a, con("::", t, l)))).toBe(
      "a\n:: (if b\n    then xxxx\n    else yyyy)\n:: l",
    );
  });

  test("lines inside a sequence are indented by the keyword before it", () => {
    const t = ite(seq([v("aaaa")], b), seq([v("cccc")], d), ite(x, y, v("zzzz")));
    expect(new TermPrinter({ width: 11 }).format(termOfLib(t))).toBe(
      "if (aaaa;\n    b)\nthen (cccc;\n      d)\nelse if x\n  then y\n  else zzzz",
    );
  });

  test("type arguments", () => {
    const f = termOfLib(
      term(new lib.Mir_Term_view_Sym(appliedSym("f", [ty("int"), ty("list", ty("bool"))]))),
    );
    expect(`${f}`).toBe("f");
    expect(new TermPrinter({ typeArguments: true }).format(f)).toBe("f<int, bool list>");
  });

  test("hidden sequences", () => {
    const p = new TermPrinter({ sequences: false });
    expect(p.format(termOfLib(app("f", seq([a], int(-1n)))))).toBe("f (-1)");
  });

  test("sharing", () => {
    const p = new TermPrinter({ sharing: true });
    const twice = (t: RawTerm) => termOfLib(app("*", t, t));
    expect(`${twice(big(x))}`).toBe(`${BIG} * ${BIG}`);
    expect(p.format(twice(big(x)))).toBe(`(${BIG} as #1) * #1`);
    expect(p.format(twice(app("g", x, y)))).toBe("g x y * g x y");
    const s = termOfLib(big(x));
    expect(p.formatAll([s, s])).toEqual([`(${BIG} as #1)`, "#1"]);
  });

  test("a label is defined before it is used", () => {
    const p = new TermPrinter({ sharing: true });
    const s = big(x);
    for (const [t, expected] of [
      [record({ a: s }, s), "{ (S as #1) with a = #1 }"],
      [cases(s, { C: s }), "Case((S as #1), [(C, #1)])"],
      [app(field(s, "g"), s), "(S as #1).g #1"],
      [tuple(app(s), app(s)), "((S as #1), #1)"],
    ] as const) {
      expect(p.format(termOfLib(t))).toBe(expected.replace("S", BIG));
    }
  });

  test("sharing keeps the output small", () => {
    let t = x;
    for (let i = 0; i < 60; i++) t = app("f", t, t);
    expect(new TermPrinter({ sharing: true }).format(termOfLib(t)).length).toBeLessThan(2000);
  });

  test("inlined anonymous functions", () => {
    const inc = lambda("$inc", ["x"], app("+", x, int(1n)));
    // `fun y -> y * k`, which captures `k`
    const mul = lambda("$mul", ["k", "y"], app("*", y, v("k")));
    // `fun x -> List.map (fun y -> y * (x + 1)) l`
    const nested = lambda(
      "$nested",
      ["l", "x"],
      app("List.map", app("$mul", app("+", x, int(1n))), l),
    );
    const defs = uidMap([inc, mul, nested].map((f) => [f.name, f]));
    const p = new TermPrinter({ inlineLambdasWith: (id) => defs.get(id) });
    for (const [t, expected] of [
      [app("map", sym("$inc"), l), "map (fun x -> x + 1) l"],
      [app("map", app("$mul", int(-2n))), "map (fun y -> y * -2)"],
      [app("$nested", v("k")), "fun x -> List.map (fun y -> y * (x + 1)) k"],
      [app("$mul", app("g", app("$mul", v("k")))), "fun y -> y * g (fun y -> y * k)"],
      [app("$inc", x), "$inc x"],
    ] as const) {
      expect(p.format(termOfLib(t))).toBe(expected);
    }
    expect(print(app("map", sym("$inc"), l))).toBe("map $inc l");
  });

  test("no labels where captured variables are replaced", () => {
    const s = big(v("k"));
    const f = lambda("$l", ["k", "x"], tuple(s, s));
    const p = new TermPrinter({
      sharing: true,
      inlineLambdasWith: (id) => (id.equals(f.name) ? f : undefined),
    });
    expect(p.formatAll([f.body, termOfLib(app("$l", a))])).toEqual([
      "((f k k k k k k k k as #1), #1)",
      "fun x -> (f a a a a a a a a, f a a a a a a a a)",
    ]);
  });
});

/*
Overrides
=========
*/

describe("overrides", () => {
  test("names, at any depth", () => {
    class P extends TermPrinter {
      override constructor_(c: AppliedSymbol): Doc {
        return text(c.id.shortName.replace(/^Side_/, ""));
      }
      override operator(s: AppliedSymbol): Doc {
        return s.id.shortName === "&&" ? text("and") : super.operator(s);
      }
      override uid(id: Uid): Doc {
        return id.shortName === "x" ? text("X") : super.uid(id);
      }
    }
    const t = app("&&", app("=", field(x, "side"), con("Side_buy")), app("f", con("Some", x)));
    expect(new P().format(termOfLib(t))).toBe("X.side = buy and f (Some X)");
  });

  test("terms, with the parentheses of their context", () => {
    /** Prints `f t` as `t + t`, and `nth i xs` as `ARG-i` */
    class P extends TermPrinter {
      override term(t: Term, prec: number): Doc {
        if (t.kind === "apply" && t.function.kind === "symbol") {
          const name = t.function.symbol.id.shortName;
          const [u] = t.arguments;
          if (name === "f") return super.term(termOfLib(app("+", u!.raw, u!.raw)), prec);
          if (name === "nth") return concat(text("ARG-"), this.term(u!, Precedence.ATOM));
        }
        return super.term(t, prec);
      }
    }
    const p = new P();
    expect(p.format(termOfLib(app("*", app("f", app("f", x)), y)))).toBe("(x + x + (x + x)) * y");
    expect(p.format(termOfLib(app("g", app("nth", int(1n), l))))).toBe("g ARG-1");
  });
});
