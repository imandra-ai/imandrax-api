open Build

type t = {
  options: Adapter.options;
  value: Adapter.value;
  expected: string;
}

let case ?(options : Adapter.options = Adapter.default) (t : Term.t)
    (expected : string) : t =
  { options; value = Term t; expected }

let ty_case (t : Type.t) (expected : string) : t =
  { options = Adapter.default; value = Type t; expected }

let short : Adapter.options = { Adapter.default with short = true }
let sharing : Adapter.options = { Adapter.default with sharing = true }
let a : Term.t = var "a"
let b : Term.t = var "b"
let c : Term.t = var "c"
let d : Term.t = var "d"
let x : Term.t = var "x"
let y : Term.t = var "y"
let z : Term.t = var "z"
let l : Term.t = var "l"
let r : Term.t = var "r"
let ite : Term.t = if_ a b c

let constants : t list =
  [
    case (int (-1)) "-1";
    case
      (const (Const_z (Z.of_string "123456789012345678901234567890")))
      "123456789012345678901234567890";
    case (bool true) "true";
    case (real 3 1) "3.0";
    case (real (-1) 2) "-1.0 /. 2.0";
    case (const (Const_real_approx "1.4142")) "1.4142";
    case (float 1.) "1.0";
    case (float 0.0001) "0.0001";
    case (float 0.00001) "1e-05";
    case (float 1.5e-7) "1.5e-07";
    case (float 1e15) "1000000000000000.0";
    case (float 1e16) "1e+16";
    case (float (-1.25e300)) "-1.25e+300";
    case (float (-0.)) "-0.0";
    case (float infinity) "inf";
    case (float neg_infinity) "-inf";
    case (float nan) "nan";
    ( case (string "a\"b\\\n\t\r\001\127\xc3\xa9") {|"a\"b\\\n\t\r\001\127|}
    |> fun c -> { c with expected = c.expected ^ "\xc3\xa9\"" } );
    case (const (Const_uid (uid "u"))) "u";
  ]

let forms : t list =
  [
    case (app "f" [ int (-1); x ]) "f (-1) x";
    case (app "f" [ app "g" [ x ] ]) "f (g x)";
    case (app "f" []) "f";
    case (apply (app "f" [ x ]) [ y ]) "(f x) y";
    case (apply (field r "g") [ y ]) "r.g y";
    case
      (if_ a (seq [ b ] c) (if_ d x y))
      "if a then (b; c) else if d then x else y";
    case (field ite "f") "(if a then b else c).f";
    case (tuple_field (app "f" [ x ]) 1) "(f x).1";
    case (tuple [ ite; tuple [ x; y ] ]) "((if a then b else c), (x, y))";
    case (seq [ seq [ a ] b; c ] d) "(a; b); c; d";
    case (con "C" []) "C";
    case (con "Some" [ con "Some" [ x ] ]) "Some (Some x)";
    case (con "C" [ app "f" [ x ]; y ]) "C (f x, y)";
    case
      (con ~labels:[ "a"; "b" ] "C" [ x; seq [ a ] b ])
      "C { a = x; b = (a; b) }";
    case (app "f" [ con ~labels:[ "a" ] "C" [ x ] ]) "f (C { a = x })";
    case (record [ "a", x; "b", ite ]) "{ a = x; b = if a then b else c }";
    case (record ~rest:(app "f" [ r ]) [ "a", x ]) "{ (f r) with a = x }";
    case (list []) "[]";
    case (list [ x; ite ]) "[x; if a then b else c]";
    case (con "::" [ x; con "::" [ y; l ] ]) "x :: y :: l";
    case (con "::" [ con "::" [ x; l ]; l ]) "(x :: l) :: l";
    case (destruct "Some" 0 (app "f" [ x ])) "Option.get (f x)";
    case (destruct "::" 0 (destruct "::" 1 l)) "List.hd (List.tl l)";
    case (destruct "C" 1 ite) "Destruct(C, 1, (if a then b else c))";
    case (is_a "::" (app "f" [ x ])) "f x <> []";
    case (app "not" [ is_a "[]" x ]) "not (x = [])";
    case (app "not" [ is_a "C" x ]) "not (Is_a(C, x))";
    case
      (Build.case x [ "::", a; "C", b ] ~default:c)
      "Case(x, [((::), a); (C, b)], c)";
    case (Build.case x [ "C", a ]) "Case(x, [(C, a)])";
  ]

let operators : t list =
  [
    case (app "*" [ app "+" [ x; y ]; z ]) "(x + y) * z";
    case (app "+" [ app "*" [ x; y ]; z ]) "x * y + z";
    case (app "-" [ x; app "-" [ y; z ] ]) "x - (y - z)";
    case (app "**" [ app "**" [ x; y ]; z ]) "(x ** y) ** z";
    case (app "mod" [ app "/" [ x; y ]; z ]) "x / y mod z";
    case (app "@" [ x; app "@" [ y; z ] ]) "x @ y @ z";
    case (app "@" [ con "::" [ x; l ]; r ]) "x :: l @ r";
    case (app "=" [ app "^" [ x; y ]; app "<" [ y; z ] ]) "x ^ y = (y < z)";
    case
      (app "implies" [ app "implies" [ a; b ]; app "||" [ c; d ] ])
      "(a ==> b) ==> c || d";
    case (app "explies" [ app "explies" [ a; b ]; c ]) "a <== b <== c";
    case (app "iff" [ app "iff" [ a; b ]; c ]) "(a <==> b) <==> c";
    case (app "iff" [ a; app "iff" [ b; c ] ]) "a <==> (b <==> c)";
    case
      (app "&&" [ app "&&" [ a; b ]; app "&&" [ c; app "||" [ x; y ] ] ])
      "a && b && c && (x || y)";
    case (app "~-" [ app "f" [ x ] ]) "-f x";
    case (app "~-" [ app "~-" [ x ] ]) "-(-x)";
    case (app "~-." [ app "+." [ x; y ] ]) "-.(x +. y)";
    case (app "*." [ x; real 1 2 ]) "x *. (1.0 /. 2.0)";
    case (app "+" [ x ]) "(+) x";
    case (app "f" [ sym "*"; sym "mod"; sym "implies" ]) "f ( * ) (mod) (==>)";
    case (app "Real.<" [ x; y ]) "Real.(<) x y";
    case (app "\xc3\x89t\xc3\xa9.+." [ x; y ]) "\xc3\x89t\xc3\xa9.(+.) x y";
    case (app "let*" [ x; y ]) "( let* ) x y";
    case (app "M.and+" [ x; y ]) "M.(and+) x y";
    case (app "+!" [ app "*!" [ x; y ]; z ]) "x *! y +! z";
    case (app "List.map" [ sym "f"; l ]) "List.map f l";
  ]

let names : t list =
  let op = apply (sym_of (hashed_uid "@")) [ x; y ] in
  let v = var_of (local_uid "x" 12) in
  [
    case op (Printf.sprintf "(@%s) x y" (hash_suffix "@"));
    case op "x @ y" ~options:short;
    case v "x/12";
    case v "x" ~options:short;
  ]

let types : t list =
  [
    ty_case
      (arrow (tyvar "a") (arrow (tyvar "'b") (tcon "int")))
      "'a -> 'b -> int";
    ty_case (arrow (arrow t0 t0) t0) "(t -> t) -> t";
    ty_case (arrow (product [ t0; t0 ]) t0) "t * t -> t";
    ty_case (product [ product [ t0; t0 ]; arrow t0 t0 ]) "(t * t) * (t -> t)";
    ty_case (tcon "list" ~args:[ tcon "option" ~args:[ t0 ] ]) "t option list";
    ty_case (tcon "list" ~args:[ product [ t0; t0 ] ]) "(t * t) list";
    ty_case (tcon "u" ~args:[ arrow t0 t0; t0 ]) "(t -> t, t) u";
  ]

let options : t list =
  let twice t = app "*" [ t; t ] in
  let big = app "f" [ x; x; x; x; x; x ] in
  let f = sym_of (uid "f") ~types:[ tcon "int"; tcon "list" ~args:[ t0 ] ] in
  [
    case f "f";
    case f "f<int, t list>"
      ~options:{ Adapter.default with type_arguments = true };
    case
      (app "f" [ seq [ a ] (int (-1)) ])
      "f (-1)"
      ~options:{ Adapter.default with sequences = false };
    case (twice big) "f x x x x x x * f x x x x x x";
    (* 8 subterms get a label, 7 do not *)
    case (twice big) "(f x x x x x x as #1) * #1" ~options:sharing;
    case
      (twice (app "f" [ x; x; x; x; x ]))
      "f x x x x x * f x x x x x" ~options:sharing;
    (* a label is defined where the term is first read *)
    case
      (record ~rest:big [ "a", big ])
      "{ (f x x x x x x as #1) with a = #1 }" ~options:sharing;
    case
      (Build.case big [ "C", big ])
      "Case((f x x x x x x as #1), [(C, #1)])" ~options:sharing;
    (* the outer of two labelled terms has the lower number *)
    case
      (tuple [ app "g" [ big ]; app "g" [ big ]; big ])
      "((g (f x x x x x x as #2) as #1), #1, #2)" ~options:sharing;
  ]

let all : (string * t list) list =
  [
    "constants", constants;
    "forms", forms;
    "operators", operators;
    "names", names;
    "types", types;
    "options", options;
  ]
