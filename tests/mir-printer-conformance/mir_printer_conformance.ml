(** Conformance test of the clients' MIR printers *)

let env_int (name : string) (default : int) : int =
  match Option.bind (Sys.getenv_opt name) int_of_string_opt with
  | Some n -> n
  | None -> default

let seed : int =
  Random.self_init ();
  env_int "QCHECK_SEED" (Random.int 1_000_000_000)

let count : int = env_int "MIR_PRINTER_CONFORMANCE_COUNT" 2000

(** Report one check, and return whether it passed *)
let report (name : string) (failures : string list) : bool =
  if failures = [] then
    Printf.printf "  \u{2713} %s\n%!" name
  else (
    Printf.printf "  \u{2717} %s\n%!" name;
    List.iter (Printf.printf "%s\n%!") failures
  );
  failures = []

let show : (string, string) result -> string = function
  | Ok s -> s
  | Error msg -> "error: " ^ msg

(* Fixed cases
   =========== *)

let check_case (client : Adapter.t) (c : Cases.t) : string option =
  let got = Adapter.print client c.options c.value in
  if got = Ok c.expected then
    None
  else
    Some
      (Printf.sprintf
         "      options:  %s\n      expected: %s\n      got:      %s"
         (Adapter.show_options c.options)
         c.expected (show got))

let fixed_cases (client : Adapter.t) : bool list =
  List.map
    (fun (group, cases) ->
      report
        (Printf.sprintf "%s (%d cases)" group (List.length cases))
        (List.filter_map (check_case client) cases))
    Cases.all

(* Random values
   ============= *)

let property (name : string) (gen : 'a QCheck2.Gen.t) (print : 'a -> string)
    (check : 'a -> bool) : bool =
  let cell = QCheck2.Test.make_cell ~name ~count ~print gen check in
  let rand = Random.State.make [| seed |] in
  match QCheck2.Test.check_cell_exn ~rand cell with
  | () -> report name []
  | exception QCheck2.Test.Test_fail (_, details) -> report name details
  | exception QCheck2.Test.Test_error (_, input, e, _) ->
    report name [ input; Printexc.to_string e ]

let without_whitespace (s : string) : string =
  String.concat ""
    (String.split_on_char ' ' (String.concat "" (String.split_on_char '\n' s)))

(** The spec leaves where lines break to each client *)
let width_only_changes_whitespace (client : Adapter.t) : bool =
  property "a width only changes whitespace"
    QCheck2.Gen.(pair (int_range 1 60) Random_terms.gen)
    (fun (width, (o, v)) ->
      Printf.sprintf
        "      options:  %s\n      one line: %s\n      width %d:\n%s"
        (Adapter.show_options o)
        (show (Adapter.print client o v))
        width
        (show (Adapter.print client { o with width = Some width } v)))
    (fun (width, (o, v)) ->
      match
        ( Adapter.print client o v,
          Adapter.print client { o with width = Some width } v )
      with
      | Ok flat, Ok broken ->
        (not (String.contains flat '\n'))
        && without_whitespace flat = without_whitespace broken
      | _ -> false)

let agree (c1 : Adapter.t) (c2 : Adapter.t) : bool =
  property
    (Printf.sprintf "%s and %s print alike" c1.name c2.name)
    Random_terms.gen
    (fun (o, v) ->
      Printf.sprintf "      options:  %s\n      %s: %s\n      %s: %s"
        (Adapter.show_options o) c1.name
        (show (Adapter.print c1 o v))
        c2.name
        (show (Adapter.print c2 o v)))
    (fun (o, v) ->
      match Adapter.print c1 o v, Adapter.print c2 o v with
      | Ok s1, Ok s2 -> s1 = s2
      | _ -> false)

(* Main
   ==== *)

let finish (results : bool list) : unit =
  if List.mem false results then (
    Printf.printf "failed (set QCHECK_SEED=%d to reproduce)\n" seed;
    exit 1
  ) else
    print_endline "all passed"

let () =
  match Array.to_list Sys.argv with
  | [ _; "spec"; name; command ] ->
    Printf.printf "MIR printer conformance, %s (seed %d)\n%!" name seed;
    let client = Adapter.start ~name command in
    let fixed = fixed_cases client in
    let results = fixed @ [ width_only_changes_whitespace client ] in
    Adapter.stop client;
    finish results
  | [ _; "agreement"; name1; command1; name2; command2 ] ->
    Printf.printf "MIR printer conformance, %s and %s (seed %d)\n%!" name1 name2
      seed;
    let c1 = Adapter.start ~name:name1 command1 in
    let c2 = Adapter.start ~name:name2 command2 in
    let results = [ agree c1 c2 ] in
    Adapter.stop c1;
    Adapter.stop c2;
    finish results
  | _ ->
    prerr_endline
      "usage: mir_printer_conformance spec NAME COMMAND\n\
      \       mir_printer_conformance agreement NAME1 COMMAND1 NAME2 COMMAND2";
    exit 2
