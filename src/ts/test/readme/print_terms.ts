import { Client } from "@imandra/imandrax-api";
import type { Variable } from "@imandra/imandrax-api/mir";
import { type Doc, TermPrinter, text } from "@imandra/imandrax-api/mir_printer";
import { withUidStyle } from "@imandra/imandrax-api/uid_print_style";

const apiKey = process.env.IMANDRAX_API_KEY || process.env.IMANDRA_UNI_KEY;

/** Prints the variable `qty` as `quantity`, and everything else as usual */
class Renamed extends TermPrinter {
  override var(v: Variable): Doc {
    return v.id.shortName === "qty" ? text("quantity") : super.var(v);
  }
}

await using client = await Client.connect({ apiKey });

await client.evalSrc(`
type bill = { subtotal: int; tax: int }
let bill price qty = { subtotal = price * qty; tax = price * qty / 10 }
`);
const res = await client.decompose("bill");
if (res.decomposition === undefined)
  throw new Error(`decomposition failed: ${res.errors.join("\n")}`);
const { invariant } = res.decomposition.regions[0]!;

withUidStyle("short", () => {
  console.log(`${invariant}`);
  // { subtotal = price * qty; tax = price * qty / 10 }

  console.log(new TermPrinter({ width: 40 }).format(invariant));
  // {
  //   subtotal = price * qty;
  //   tax = price * qty / 10
  // }

  console.log(new Renamed().format(invariant));
  // { subtotal = price * quantity; tax = price * quantity / 10 }
});
