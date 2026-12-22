/**
 * Printing MIR terms and types, in a syntax close to IML
 *
 * A term's `toString` prints it on one line. A `TermPrinter` has options, e.g. a width to break
 * lines at, and can be customised by overriding its methods. What these methods return is a
 * `Doc`: text with the places where it can break into lines, made with the functions here.
 *
 * @module
 */

export { Precedence, TermPrinter, type TermPrinterOptions } from "./internal/mir_printer.js";
export {
  type Doc,
  concat,
  enclosed,
  group,
  line,
  lineOr,
  nest,
  parens,
  render,
  separated,
  softline,
  text,
} from "./internal/pretty.js";
