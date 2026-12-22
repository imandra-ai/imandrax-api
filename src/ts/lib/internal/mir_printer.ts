// The implementation of the `mir_printer` module: see `../mir_printer.ts` for what is public
//
// `./mir.ts` imports this module for its `toString` methods, and this one imports it: nothing at
// the top level of either may use the other.

import {
  type AppliedSymbol,
  type Apply,
  type Const,
  type Construct,
  type FunctionDefinition,
  type Rational,
  type SymbolTerm,
  type Term,
  type Type,
  TypeBase,
  type Uid,
  type ValueMap,
  type Variable,
  variableMap,
} from "./mir.js";
import {
  INFIX_OPERATORS,
  type Level,
  OPERATOR_ALIASES,
  UNARY_OPERATORS,
} from "./pp_operator_data.js";
import {
  type Doc,
  concat,
  enclosed,
  group,
  line,
  nest,
  parens,
  render,
  separated,
  text,
} from "./pretty.js";

/**
 * How tightly a term binds: it gets parentheses in a place that requires a higher level
 *
 * For example, `*` requires at least its own level on its left. `+` has a lower one, so `x + y`
 * gets parentheses there: `(x + y) * z`.
 */
export const Precedence = {
  /** `a; b` and `fun x -> a`; required of a whole term, so nothing gets parentheses */
  ANY: 0,
  /** `if a then b else c`; required of e.g. its branches */
  BRANCH: 1,
  /** Not the level of any term; required of e.g. the elements of a tuple */
  ELEMENT: 2,
  // 10 to 29: infix operators, one level for each row of the operator table
  /** `-a` and negative numbers */
  UNARY_MINUS: 30,
  /** `f a` and `C a` */
  APPLICATION: 40,
  /** Names, other literals, `r.a` and anything in brackets; required of e.g. arguments */
  ATOM: 50,
} as const;

const LOOSEST_OPERATOR = 10;

// Precedence of types
const ARROW = Precedence.ANY;
const PRODUCT = Precedence.BRANCH;
const TYPE_ATOM = Precedence.ELEMENT;

/*
Operators
=========
*/

/** The table goes from the tightest to the loosest operators, and levels the other way */
const INFIX_LEVELS: ReadonlyMap<number, Level> = new Map(
  [...INFIX_OPERATORS].reverse().map((l, i) => [LOOSEST_OPERATOR + i, l]),
);
if (Math.max(...INFIX_LEVELS.keys()) >= Precedence.UNARY_MINUS) {
  throw new Error("The operator table has more levels than `Precedence` has room for");
}
const LEVEL_OF_NAME: ReadonlyMap<string, number> = new Map(
  [...INFIX_LEVELS].flatMap(([n, l]) => l.names.map((name) => [name, n] as const)),
);
/** Longest prefixes first */
const LEVEL_OF_PREFIX = [...INFIX_LEVELS]
  .flatMap(([level, l]) => l.prefixes.map((prefix) => ({ prefix, level })))
  .sort((a, b) => b.prefix.length - a.prefix.length);

/**
 * Users can define operators, so there is no list of all of them: any name made of these
 * characters is one
 */
const SYMBOLIC_OPERATOR = /^[!$%&*+\-./:<=>?@^|~#]+$/;
/** E.g. `let*`, `and+` */
const BINDING_OPERATOR = /^(let|and)[!$%&*+\-./:<=>?@^|~#]+$/;

/** The level of an infix operator, `undefined` if `op` is not one */
function infixLevel(op: string): number | undefined {
  const level = LEVEL_OF_NAME.get(op);
  if (level !== undefined || !SYMBOLIC_OPERATOR.test(op)) return level;
  // As in OCaml, the first characters decide: `+!` is on the level of `+`
  return LEVEL_OF_PREFIX.find((l) => op.startsWith(l.prefix))?.level;
}

/** Whether `name`, without a module path, is an operator rather than an identifier */
function isOperator(name: string): boolean {
  return (
    LEVEL_OF_NAME.has(name) || // has the ones that are words, such as `mod`
    SYMBOLIC_OPERATOR.test(name) ||
    BINDING_OPERATOR.test(name)
  );
}

/** `["Real.", "<"]` for `Real.<`, and `["", "<"]` for `<` */
function splitModulePath(name: string): readonly [string, string] {
  let start = 0;
  // Only a dot after a capitalised name ends a module: `+.` is an operator
  while (/^\p{Lu}/u.test(name.slice(start))) {
    const dot = name.indexOf(".", start);
    if (dot < 0) break;
    start = dot + 1;
  }
  return [name.slice(0, start), name.slice(start)];
}

const LEVEL_OF_DIVISION = infixLevel("/.")!;
const LEVEL_OF_EQUALITY = infixLevel("=")!;
const LEVEL_OF_CONS = infixLevel("::")!;

/**
 * What an operator on `level` requires of its left and right operands
 *
 * The side it associates to can have the same level: `-` is left-associative, so `(a - b) - c`
 * is `a - b - c`, and `a - (b - c)` keeps its parentheses.
 */
function operandsPrec(level: number): readonly [number, number] {
  switch (INFIX_LEVELS.get(level)!.associativity) {
    case "left":
      return [level, level + 1];
    case "right":
      return [level + 1, level];
    case "none":
      return [level + 1, level + 1];
  }
}

/** `a op b op c`, on one line or with a line for each operand */
function infixChain(operands: readonly Doc[], op: Doc, opWidth: number): Doc {
  // Lines inside an operand start where the operand does, after `op` and a space
  const xs = operands.map((x, i) => (i === 0 ? x : nest(opWidth + 1, x)));
  return group(separated(xs, concat(line, op, text(" "))));
}

/** What `id` is as an operator: its printed name, or the operator it is an alias of */
function operatorText(id: Uid): string {
  // The whole name, so that `Real.<` is not infix: `x < y` would read as comparing ints
  const name = `${id}`;
  return OPERATOR_ALIASES.get(name) ?? name;
}

/** The name of an operator where it is not infix, e.g. `(+)` or `Real.(<)`, else `undefined` */
function nameAsValue(id: Uid): string | undefined {
  const printed = `${id}`;
  const alias = OPERATOR_ALIASES.get(printed);
  if (alias !== undefined) return `(${alias})`;
  const [path, name] = splitModulePath(id.shortName);
  if (!isOperator(name)) return undefined;
  const op = printed.slice(path.length); // unlike `name`, with the hash if it is printed
  // `(*` would start a comment, and `*)` end one
  return op.startsWith("*") || op.endsWith("*") ? `${path}( ${op} )` : `${path}(${op})`;
}

/*
Constants
=========
*/

/** Characters that have to be escaped in a string literal, and how */
const ESCAPES: ReadonlyMap<string, string> = new Map([
  ['"', '\\"'],
  ["\\", "\\\\"],
  ["\n", "\\n"],
  ["\t", "\\t"],
  ["\r", "\\r"],
]);

/** `s` as it is written in IML, e.g. `"a\"b"` for `a"b` */
function stringLiteral(s: string): string {
  const escaped = s.replace(/["\\\x00-\x1f\x7f]/g, (c) => {
    return ESCAPES.get(c) ?? `\\${String(c.charCodeAt(0)).padStart(3, "0")}`;
  });
  return `"${escaped}"`;
}

function realLiteral(x: Rational): string {
  return x.den === 1n ? `${x.num}.0` : `${x.num}.0 /. ${x.den}.0`;
}

function floatLiteral(x: number): string {
  if (Number.isNaN(x)) return "nan";
  if (!Number.isFinite(x)) return x > 0 ? "inf" : "-inf";
  if (Object.is(x, -0)) return "-0.0";
  // The fewest digits that read back as `x`, as `<mantissa>e<sign><exponent>`
  const [mantissa, e] = x.toExponential().split("e") as [string, string];
  const exponent = Number(e);
  if (exponent >= -4 && exponent < 16) {
    // JS prints these without an exponent
    return Number.isInteger(x) ? `${x}.0` : `${x}`;
  }
  return `${mantissa}e${exponent < 0 ? "-" : "+"}${String(Math.abs(exponent)).padStart(2, "0")}`;
}

export function constToString(c: Const): string {
  switch (c.kind) {
    case "float":
      return floatLiteral(c.value);
    case "string":
      return stringLiteral(c.value);
    case "int":
    case "bool":
      return `${c.value}`;
    case "rational":
      return realLiteral(c.value);
    case "realApprox":
      return c.value;
    case "uid":
      return `${c.uid}`;
  }
}

/**
 * How tightly the literal of `c` binds: a negative one like a unary minus, and a rational like
 * the division it prints as
 */
function constantLevel(c: Const): number {
  switch (c.kind) {
    case "string":
    case "bool":
    case "uid":
      return Precedence.ATOM;
    default:
      if (c.kind === "rational" && c.value.den !== 1n) return LEVEL_OF_DIVISION;
      return constToString(c).startsWith("-") ? Precedence.UNARY_MINUS : Precedence.ATOM;
  }
}

/*
Shared subterms
===============
*/

/** The size, in subterms, from which a repeated subterm gets a label */
const SHARED_MIN_SIZE = 8;

/**
 * The subterms to label: large, and occurring more than once
 *
 * A subterm is shared when several terms hold the same object. Not recursive, and visits each
 * object once.
 */
function sharedSubterms(terms: readonly Term[]): Set<Term> {
  const occurrences = new Map<Term, number>();
  const sizes = new Map<Term, number>();
  const stack = terms.map((term) => ({ term, visited: false }));
  for (let item = stack.pop(); item !== undefined; item = stack.pop()) {
    const { term: t, visited } = item;
    if (visited) {
      sizes.set(
        t,
        t.subterms.reduce((n, u) => n + sizes.get(u)!, 1),
      );
      continue;
    }
    const n = (occurrences.get(t) ?? 0) + 1;
    occurrences.set(t, n);
    if (n === 1) {
      stack.push({ term: t, visited: true });
      for (const u of t.subterms) {
        stack.push({ term: u, visited: false });
      }
    }
  }
  const shared = new Set<Term>();
  for (const [t, n] of occurrences) {
    if (n > 1 && sizes.get(t)! >= SHARED_MIN_SIZE) shared.add(t);
  }
  return shared;
}

/*
Printer
=======
*/

/** The options of a `TermPrinter` */
export interface TermPrinterOptions {
  /** The number of columns to fit in where possible; everything is on one line without it */
  readonly width?: number | undefined;
  /**
   * If true, print a polymorphic function with the types it is used at, e.g.
   * `List.map<int, bool> f xs` instead of `List.map f xs`; false by default
   */
  readonly typeArguments?: boolean | undefined;
  /**
   * If false, print only the last term of a sequence, e.g. `c` instead of `a; b; c`; true by
   * default
   */
  readonly sequences?: boolean | undefined;
  /**
   * How to look up a function's definition by uid, e.g. `(id) => db.findFunction(id)`. If given,
   * print the parameters and body of an anonymous function instead of its name, e.g.
   * `List.map (fun x -> x + 1) xs` instead of `List.map $lambda xs`
   */
  readonly inlineLambdasWith?: ((id: Uid) => FunctionDefinition | undefined) | undefined;
  /**
   * Whether to print a large subterm that occurs several times only once, as `(... as #1)`, and
   * as `#1` after that; false by default. A term can be exponentially larger without it. Repeats
   * inside inlined anonymous functions are not looked for.
   */
  readonly sharing?: boolean | undefined;
}

/** What captured variables stand for, with the bindings that were in place there */
type Bindings = ValueMap<Variable, Binding>;
interface Binding {
  readonly term: Term;
  readonly bindings: Bindings | undefined;
}

/** A document, and how tightly it binds */
type Leveled = readonly [Doc, number];

/**
 * Prints terms and types; override its methods to customise it
 *
 * @example
 * ```ts
 * class Short extends TermPrinter {
 *   override constructor_(c: AppliedSymbol): Doc {
 *     return text(c.id.shortName.replace(/^Foo_/, ""));
 *   }
 * }
 * ```
 */
export class TermPrinter {
  private readonly options: TermPrinterOptions;

  // State of one printing, set by `formatAll`
  private shared: ReadonlySet<Term> = new Set();
  private labels = new Map<Term, number>();
  /** For the variables of the anonymous functions being printed */
  private bindings: Bindings | undefined;

  constructor(options: TermPrinterOptions = {}) {
    this.options = options;
  }

  /*
  Entry points
  ------------
  */

  /** Print a term or a type, to a string */
  format(x: Term | Type): string {
    if (x instanceof TypeBase) {
      return render(this.type(x, ARROW), this.options.width);
    }
    return this.formatAll([x])[0]!;
  }

  /**
   * Print several terms, e.g. the constraints of a region
   *
   * With `sharing`, a subterm is labelled in the first term that has it, and the ones after refer
   * to it.
   */
  formatAll(terms: Iterable<Term>): string[] {
    const ts = [...terms];
    // Restored after, as an override can print something else with the same printer
    const { shared, labels, bindings } = this;
    this.shared = this.options.sharing ? sharedSubterms(ts) : new Set();
    this.labels = new Map();
    this.bindings = undefined;
    try {
      return ts.map((t) => render(this.term(t, Precedence.ANY), this.options.width));
    } finally {
      this.shared = shared;
      this.labels = labels;
      this.bindings = bindings;
    }
  }

  /*
  Names
  -----
  */

  /** A name, short or full as `uid_print_style` says */
  uid(id: Uid): Doc {
    return text(`${id}`);
  }

  /** A local variable */
  var(v: Variable): Doc {
    return this.uid(v.id);
  }

  /** A symbol anywhere but as an infix operator or a unary minus */
  function(s: AppliedSymbol): Doc {
    const name = nameAsValue(s.id);
    const doc = name === undefined ? this.uid(s.id) : text(name);
    if (this.options.typeArguments && s.typeArguments.length > 0) {
      const types = s.typeArguments.map((t) => this.type(t, ARROW));
      return concat(doc, enclosed("<", types, ">", ","));
    }
    return doc;
  }

  /** A symbol as an infix operator or a unary minus; this only changes its text */
  operator(s: AppliedSymbol): Doc {
    const op = operatorText(s.id);
    return text(UNARY_OPERATORS.get(op) ?? op);
  }

  /** A constructor, except in lists */
  constructor_(c: AppliedSymbol): Doc {
    const name = nameAsValue(c.id);
    return name === undefined ? this.uid(c.id) : text(name);
  }

  /** A record field, or the label of a constructor's argument */
  field(id: Uid): Doc {
    return this.uid(id);
  }

  /** A literal */
  constant(c: Const): Doc {
    return c.kind === "uid" ? this.uid(c.uid) : text(constToString(c));
  }

  /*
  Types
  -----
  */

  /**
   * A type
   *
   * `prec` is 0 anywhere, 1 to put parentheses around `a -> b`, and 2 around `a * b` too.
   */
  type(t: Type, prec: number): Doc {
    let doc: Doc;
    let level: number;
    switch (t.kind) {
      case "variable":
        return concat(text(t.name.shortName.startsWith("'") ? "" : "'"), this.uid(t.name));
      case "arrow":
        doc = concat(this.type(t.domain, PRODUCT), text(" ->"), line, this.type(t.codomain, ARROW));
        level = ARROW;
        break;
      case "tuple":
        doc = separated(
          t.elements.map((x) => this.type(x, TYPE_ATOM)),
          concat(text(" *"), line),
        );
        level = PRODUCT;
        break;
      case "constructed": {
        const name = this.uid(t.constructor_);
        const args = t.arguments;
        if (args.length === 0) return name;
        if (args.length === 1) return concat(this.type(args[0]!, TYPE_ATOM), text(" "), name);
        const types = args.map((x) => this.type(x, ARROW));
        return concat(enclosed("(", types, ")", ","), text(" "), name);
      }
    }
    return group(level < prec ? parens(doc) : doc);
  }

  /*
  Terms
  -----
  */

  /**
   * A term
   *
   * `prec` is what the context requires, see `Precedence`; pass it on when printing something
   * else in place of `t`.
   */
  term(t: Term, prec: number): Doc {
    // The parts of `t` have to be printed in the order they read in, so that a label is defined
    // before it is used
    if (this.isShared(t)) {
      const seen = this.labels.get(t);
      if (seen !== undefined) return text(`#${seen}`);
      const label = this.labels.size + 1;
      this.labels.set(t, label);
      const [doc] = this.leveled(t, Precedence.ANY);
      return parens(concat(doc, text(` as #${label}`)));
    }
    const [doc, level] = this.leveled(t, prec);
    return level < prec ? parens(doc) : doc;
  }

  /**
   * The document of `t`, without its own parentheses, and how tightly it binds
   *
   * A term that prints as another one passes `prec` on to it.
   */
  private leveled(t: Term, prec: number): Leveled {
    const { ANY, BRANCH, ELEMENT, UNARY_MINUS, APPLICATION, ATOM } = Precedence;
    switch (t.kind) {
      case "constant":
        return [this.constant(t.value), constantLevel(t.value)];
      case "var": {
        const bound = this.bindings?.get(t.var);
        if (bound === undefined) return [this.var(t.var), ATOM];
        return [this.withBindings(bound.bindings, () => this.term(bound.term, prec)), ATOM];
      }
      case "symbol": {
        const f = this.lambda(t.symbol);
        return f === undefined ? [this.function(t.symbol), ATOM] : [this.fun(f, []), ANY];
      }
      case "if":
        return [
          group(
            concat(
              this.branch("if ", t.condition),
              line,
              this.branch("then ", t.thenBranch),
              line,
              this.branch("else ", t.elseBranch),
            ),
          ),
          BRANCH,
        ];
      case "apply": {
        const args = t.arguments;
        if (args.length === 0) return [this.term(t.function, prec), ATOM];
        if (t.function.kind !== "symbol") {
          return [this.application(this.term(t.function, ATOM), args), APPLICATION];
        }
        const s = t.function.symbol;
        const f = this.lambda(s);
        if (f !== undefined && args.length < f.arguments.length) return [this.fun(f, args), ANY];
        const op = operatorText(s.id);
        const level = args.length === 2 ? infixLevel(op) : undefined;
        if (level !== undefined) return [this.infix(t, s, level), level];
        const minus = UNARY_OPERATORS.get(op);
        if (args.length === 1 && minus !== undefined) {
          const operand = nest(minus.length, this.term(args[0]!, APPLICATION));
          return [concat(this.operator(s), operand), UNARY_MINUS];
        }
        return [this.application(this.function(s), args), APPLICATION];
      }
      case "construct": {
        const c = t.constructor_;
        const args = t.arguments;
        if (args.length === 0) return [this.constructor_(c), ATOM];
        if (isNamed(c, "::") && args.length === 2) return this.list(t);
        const labels = t.labels;
        if (labels !== undefined) {
          const n = Math.min(labels.length, args.length);
          const rows = args.slice(0, n).map((a, i) => this.row(labels[i]!, a));
          const fields = enclosed("{", rows, "}", ";", " ");
          return [concat(this.constructor_(c), text(" "), fields), APPLICATION];
        }
        if (args.length === 1) return [this.application(this.constructor_(c), args), APPLICATION];
        const xs = args.map((a) => this.term(a, ELEMENT));
        const tuple = enclosed("(", xs, ")", ",");
        return [group(concat(this.constructor_(c), text(" "), tuple)), APPLICATION];
      }
      case "destruct": {
        const name = destructor(t.constructor_, t.index);
        if (name !== undefined) return [this.application(text(name), [t.term]), APPLICATION];
        const xs = [
          this.constructor_(t.constructor_),
          text(`${t.index}`),
          this.term(t.term, ELEMENT),
        ];
        return [enclosed("Destruct(", xs, ")", ","), APPLICATION];
      }
      case "isA": {
        const c = t.constructor_;
        if (isNamed(c, "::") || isNamed(c, "[]")) {
          const op = isNamed(c, "[]") ? " = []" : " <> []";
          return [concat(this.term(t.term, LEVEL_OF_EQUALITY), text(op)), LEVEL_OF_EQUALITY];
        }
        const xs = [this.constructor_(c), this.term(t.term, ELEMENT)];
        return [enclosed("Is_a(", xs, ")", ","), APPLICATION];
      }
      case "tuple": {
        const xs = t.elements.map((u) => this.term(u, ELEMENT));
        return [enclosed("(", xs, ")", ","), ATOM];
      }
      case "field":
        return [concat(this.term(t.term, ATOM), text("."), this.field(t.field.id)), ATOM];
      case "tupleField":
        return [concat(this.term(t.term, ATOM), text(`.${t.index}`)), ATOM];
      case "record": {
        let rest: Doc | undefined;
        if (t.rest !== undefined) {
          rest = concat(this.term(t.rest, ATOM), text(" with"), line);
        }
        let rows = t.rows.map((r) => this.row(r.field.id, r.value));
        if (rest !== undefined) {
          rows = [concat(rest, separated(rows, concat(text(";"), line)))];
        }
        return [rows.length > 0 ? enclosed("{", rows, "}", ";", " ") : text("{}"), ATOM];
      }
      case "case": {
        // Not printed as a `match`, as the cases bind no variables
        const scrutinee = this.term(t.scrutinee, ELEMENT);
        const arms = t.cases.map((c) =>
          enclosed("(", [this.constructor_(c.constructor_), this.term(c.rhs, ELEMENT)], ")", ","),
        );
        const xs = [scrutinee, enclosed("[", arms, "]", ";")];
        if (t.default !== undefined) xs.push(this.term(t.default, ELEMENT));
        return [enclosed("Case(", xs, ")", ","), APPLICATION];
      }
      case "sequence": {
        if (this.options.sequences === false || t.prefix.length === 0) {
          return [this.term(t.last, prec), ATOM];
        }
        const xs = t.prefix.map((x) => this.term(x, BRANCH));
        xs.push(this.term(t.last, ANY));
        return [group(separated(xs, concat(text(";"), line))), ANY];
      }
    }
  }

  /** Whether to label `t` */
  private isShared(t: Term): boolean {
    // Not where captured variables stand for something: `t` can print differently elsewhere
    return this.bindings === undefined && this.shared.has(t);
  }

  /** `f a b` */
  private application(f: Doc, args: readonly Term[]): Doc {
    const xs = args.map((a) => concat(line, this.term(a, Precedence.ATOM)));
    return group(concat(f, nest(2, concat(...xs))));
  }

  /** The condition or a branch of an `if`, after its keyword */
  private branch(keyword: string, t: Term): Doc {
    // A sequence is in parentheses, and its lines are indented to be inside them. Others are not,
    // as nested `if`s would go further to the right with each level.
    const inParens =
      t.kind === "sequence" && this.options.sequences !== false && t.prefix.length > 0;
    const indent = inParens ? keyword.length : 2;
    return concat(text(keyword), nest(indent, this.term(t, Precedence.BRANCH)));
  }

  /** `name = value`, in a record */
  private row(name: Uid, value: Term): Doc {
    const x = nest(2, concat(line, this.term(value, Precedence.BRANCH)));
    return group(concat(this.field(name), text(" ="), x));
  }

  /** `a op b`; a chain of `&&` or of `||` is printed flat, as both are associative */
  private infix(t: Apply, s: AppliedSymbol, level: number): Doc {
    const op = operatorText(s.id);
    const [a, b] = t.arguments as [Term, Term];
    const xs: Doc[] = [];
    if (op !== "&&" && op !== "||") {
      const [left, right] = operandsPrec(level);
      xs.push(this.term(a, left), this.term(b, right));
    } else {
      // In a loop, as chains can be longer than the call stack is deep
      const stack: Term[] = [b, a];
      for (let u = stack.pop(); u !== undefined; u = stack.pop()) {
        if (isApplicationOf(u, s.id) && !this.isShared(u)) {
          stack.push(u.arguments[1]!, u.arguments[0]!);
        } else {
          xs.push(this.term(u, level + 1));
        }
      }
    }
    return infixChain(xs, this.operator(s), op.length);
  }

  /** `[a; b]`, or `a :: b :: rest` if the list does not end in `[]` */
  private list(t: Construct): Leveled {
    const items = [t.arguments[0]!];
    let rest = t.arguments[1]!;
    // In a loop, as lists can be longer than the call stack is deep
    while (isCons(rest) && !this.isShared(rest)) {
      items.push(rest.arguments[0]!);
      rest = rest.arguments[1]!;
    }
    if (rest.kind === "construct" && isNamed(rest.constructor_, "[]")) {
      const xs = items.map((x) => this.term(x, Precedence.BRANCH));
      return [enclosed("[", xs, "]", ";"), Precedence.ATOM];
    }
    const [left, right] = operandsPrec(LEVEL_OF_CONS);
    const xs = items.map((x) => this.term(x, left));
    xs.push(this.term(rest, right));
    return [infixChain(xs, text("::"), 2), LEVEL_OF_CONS];
  }

  /*
  Anonymous functions
  -------------------
  They are lifted to functions of their own, which take the variables they capture as their first
  arguments: `fun x -> x + k` is `f k`, with `f k x = x + k`.
  */

  /** The definition of `s`, if it is an anonymous function to print as such */
  private lambda(s: AppliedSymbol): FunctionDefinition | undefined {
    const f = this.options.inlineLambdasWith?.(s.id);
    const isLambda = f?.kind.kind === "defined" && f.kind.fromLambda && f.arguments.length > 0;
    return isLambda ? f : undefined;
  }

  /** `fun x -> body`, for `f` applied to the variables it captures */
  private fun(f: FunctionDefinition, captured: readonly Term[]): Doc {
    const bindings = this.bindings;
    const params = f.arguments.slice(captured.length);
    const names = params.map((v) => concat(text(" "), this.var(v)));
    const inner =
      captured.length === 0
        ? undefined
        : variableMap(captured.map((term, i) => [f.arguments[i]!, { term, bindings }] as const));
    const body = this.withBindings(inner, () => this.term(f.body, Precedence.ANY));
    return group(concat(text("fun"), ...names, text(" ->"), nest(2, concat(line, body))));
  }

  private withBindings(bindings: Bindings | undefined, f: () => Doc): Doc {
    const outer = this.bindings;
    this.bindings = bindings;
    try {
      return f();
    } finally {
      this.bindings = outer;
    }
  }
}

function isNamed(c: AppliedSymbol, name: string): boolean {
  return c.id.shortName === name;
}

function isCons(t: Term): t is Construct {
  return t.kind === "construct" && t.arguments.length === 2 && isNamed(t.constructor_, "::");
}

/** Whether `t` is the function `id` applied to two arguments */
function isApplicationOf(t: Term, id: Uid): t is Apply & { readonly function: SymbolTerm } {
  return (
    t.kind === "apply" &&
    t.arguments.length === 2 &&
    t.function.kind === "symbol" &&
    t.function.symbol.id.equals(id)
  );
}

/** The function that reads the `index`-th argument of `c`, if IML has one */
function destructor(c: AppliedSymbol, index: number): string | undefined {
  if (isNamed(c, "Some") && index === 0) return "Option.get";
  if (isNamed(c, "::") && index === 0) return "List.hd";
  if (isNamed(c, "::") && index === 1) return "List.tl";
  return undefined;
}

/** What `toString` prints terms and types with */
export const defaultPrinter = new TermPrinter();
