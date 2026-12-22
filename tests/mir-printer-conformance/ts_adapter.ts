/**
 * TypeScript adapter for the MIR printer conformance test
 *
 * Runs with Node's type stripping, on the built client.
 */

import { createInterface } from "node:readline";

import { type Term, type Type, termOfLib, typeOfLib } from "../../src/ts/dist/internal/mir.js";
import { TermPrinter } from "../../src/ts/dist/mir_printer.js";
import * as twine from "../../src/ts/dist/raw/twine.js";
import * as lib from "../../src/ts/dist/raw/types.js";
import { withUidStyle } from "../../src/ts/dist/uid_print_style.js";

function decode(kind: string, data: Uint8Array): Term | Type {
  const d = new twine.Decoder(data);
  switch (kind) {
    case "term":
      return termOfLib(lib.Mir_Term_of_twine(d, d.entrypoint()));
    case "type":
      return typeOfLib(lib.Mir_Type_of_twine(d, d.entrypoint()));
    default:
      throw new Error(`unknown kind: ${kind}`);
  }
}

function reply(kind: string, options: string, data: Uint8Array): string {
  const settings: { -readonly [K in keyof Settings]: Settings[K] } = {};
  let style: "short" | "full" = "full";
  for (const option of options.split(",")) {
    const [name, value] = option.split("=");
    switch (name) {
      case "default":
        break;
      case "short":
        style = "short";
        break;
      case "width":
        settings.width = Number(value);
        break;
      case "type_arguments":
        settings.typeArguments = true;
        break;
      case "no_sequences":
        settings.sequences = false;
        break;
      case "sharing":
        settings.sharing = true;
        break;
      default:
        throw new Error(`unknown option: ${option}`);
    }
  }
  return withUidStyle(style, () => {
    const x = decode(kind, data);
    // The defaults have to be those of `toString`
    return Object.keys(settings).length > 0 ? new TermPrinter(settings).format(x) : `${x}`;
  });
}

type Settings = NonNullable<ConstructorParameters<typeof TermPrinter>[0]>;

for await (const line of createInterface({
  input: process.stdin,
  crlfDelay: Infinity,
})) {
  const [kind, options, data] = line.split(" ") as [string, string, string];
  const text = reply(kind, options, new Uint8Array(Buffer.from(data, "hex")));
  process.stdout.write(Buffer.from(text, "utf8").toString("hex") + "\n");
}
