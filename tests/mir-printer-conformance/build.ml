(* Uids are made up here, not taken from a server *)
[@@@alert "-expert"]

module Uid = Imandrax_api.Uid
module Const = Imandrax_api.Const
module Chash = Imandrax_api.Chash
module Term = Imandrax_api_mir.Term
module Type = Imandrax_api_mir.Type

(** Terms are hashconsed, so equal subterms are the same object, and are encoded
    and decoded as one. *)
let st : Term.State.t = Term.State.create ()

(* Names
   ===== *)

let uid (name : string) : Uid.t = Uid.Private_.make name Persistent

let hashed_uid (name : string) : Uid.t =
  let cname : Imandrax_api.Cname.t_ =
    { name; chash = Chash.make Chash.string name; is_key = true }
  in
  Uid.Private_.make name (Cname { cname })

let local_uid (name : string) (id : int) : Uid.t =
  Uid.Private_.make name (Generative { id; gen_kind = Local })

(** What a uid made by {!hashed_uid} prints after its name *)
let hash_suffix (name : string) : string =
  "/" ^ Chash.show (Chash.make Chash.string name)

(* Types
   ===== *)

let ty (view : (unit, Type.var, Type.t) Imandrax_api.Ty_view.view) : Type.t =
  Type.make (Term.State.ty_st st) view

let tyvar (name : string) : Type.t = ty (Var (uid name))
let arrow (a : Type.t) (b : Type.t) : Type.t = ty (Arrow ((), a, b))
let product (ts : Type.t list) : Type.t = ty (Tuple ts)

let tcon ?(args : Type.t list = []) (name : string) : Type.t =
  ty (Constr (uid name, args))

(** The type of every term here: printing does not look at it *)
let t0 : Type.t = tcon "t"

(* Terms
   ===== *)

let term (view : (Term.t, Type.t) Term.view) : Term.t = Term.make st view t0

let applied ?(types : Type.t list = []) (id : Uid.t) :
    Imandrax_api_mir.Applied_symbol.t =
  { sym = { id; ty = { params = []; ty = t0 } }; args = types; ty = t0 }

let const (c : Const.t) : Term.t = term (Const c)
let int (n : int) : Term.t = const (Const_z (Z.of_int n))
let real (n : int) (d : int) : Term.t = const (Const_q (Q.of_ints n d))
let float (x : float) : Term.t = const (Const_float x)
let string (s : string) : Term.t = const (Const_string s)
let bool (b : bool) : Term.t = const (Const_bool b)
let var_of (id : Uid.t) : Term.t = term (Var { id; ty = t0 })
let var (name : string) : Term.t = var_of (uid name)

let sym_of ?(types : Type.t list option) (id : Uid.t) : Term.t =
  term (Sym (applied ?types id))

let sym (name : string) : Term.t = sym_of (uid name)
let apply (f : Term.t) (l : Term.t list) : Term.t = term (Apply { f; l })
let app (name : string) (l : Term.t list) : Term.t = apply (sym name) l
let if_ (a : Term.t) (b : Term.t) (c : Term.t) : Term.t = term (If (a, b, c))
let seq (ts : Term.t list) (u : Term.t) : Term.t = term (Sequence (ts, u))
let tuple (l : Term.t list) : Term.t = term (Tuple { l })

let con ?(labels : string list option) (c : string) (args : Term.t list) :
    Term.t =
  term
    (Construct
       { c = applied (uid c); args; labels = Option.map (List.map uid) labels })

let list (ts : Term.t list) : Term.t =
  List.fold_right (fun t l -> con "::" [ t; l ]) ts (con "[]" [])

let destruct (c : string) (i : int) (t : Term.t) : Term.t =
  term (Destruct { c = applied (uid c); i; t })

let is_a (c : string) (t : Term.t) : Term.t =
  term (Is_a { c = applied (uid c); t })

let field (t : Term.t) (f : string) : Term.t =
  term (Field { f = applied (uid f); t })

let tuple_field (t : Term.t) (i : int) : Term.t = term (Tuple_field { i; t })

let record ?(rest : Term.t option) (rows : (string * Term.t) list) : Term.t =
  term
    (Record { rows = List.map (fun (f, t) -> applied (uid f), t) rows; rest })

let case ?(default : Term.t option) (u : Term.t)
    (cases : (string * Term.t) list) : Term.t =
  term
    (Case
       { u; cases = List.map (fun (c, t) -> applied (uid c), t) cases; default })
