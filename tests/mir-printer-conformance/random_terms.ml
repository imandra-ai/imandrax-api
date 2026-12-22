open Build
module G = QCheck2.Gen

(* The terms need not be well-typed, as printing does not look at types *)

let gen_uid (names : string list) : Uid.t G.t =
  G.(
    oneof_list names >>= fun name ->
    oneof_weighted
      [
        6, pure (uid name);
        1, pure (hashed_uid name);
        1, map (local_uid name) (int_bound 99);
      ])

let gen_fun : Uid.t G.t =
  gen_uid
    (String.split_on_char ' '
       "f not List.map Real.< Int.+ + - +. * *. / mod ** @ ^ = <> < >= && || & \
        or != $ |> lsl implies explies iff ~- ~-. :: $lambda let* M.and+ +! \
        \xc3\x89t\xc3\xa9.+")

let gen_var : Uid.t G.t = gen_uid [ "x"; "y'"; "_x_0"; "xs\xc3\xa9" ]
let gen_label : string G.t = G.oneof_list [ "a"; "b"; "M.c" ]
let gen_con : string G.t = G.oneof_list [ "C"; "M.D"; "()"; "Some"; "::"; "[]" ]

let gen_string : string G.t =
  G.(
    map (String.concat "")
      (list_size (int_bound 6)
         (oneof_list
            [
              "a";
              " ";
              "\"";
              "\\";
              "\n";
              "\t";
              "\r";
              "\000";
              "\027";
              "\127";
              "1";
              "\xc3\xa9";
              "\xf0\x9f\x98\x80";
            ])))

let gen_const : Const.t G.t =
  G.(
    oneof
      [
        map
          (fun n -> Const.Const_z (Z.of_int n))
          (oneof [ int_range (-9) 9; int ]);
        map2
          (fun n d -> Const.Const_q (Q.of_ints n d))
          (int_range (-9) 9) (int_range 1 4);
        map
          (fun x -> Const.Const_float x)
          (oneof
             [
               float;
               map float_of_int (int_range (-9) 9);
               map2
                 (fun m e -> float_of_string (Printf.sprintf "%de%d" m e))
                 (int_range (-99) 99) (int_range (-9) 20);
             ]);
        map (fun s -> Const.Const_string s) gen_string;
        map (fun b -> Const.Const_bool b) bool;
        map (fun u -> Const.Const_uid u) gen_var;
        map
          (fun s -> Const.Const_real_approx s)
          (oneof_list [ "1.41"; "-1.41" ]);
      ])

let gen_type : Type.t G.t =
  G.(
    sized_size (int_bound 8)
    @@ fix (fun self n ->
           let leaf =
             oneof
               [
                 map tyvar (oneof_list [ "a"; "'b" ]);
                 map (fun u -> ty (Constr (u, []))) (gen_uid [ "int"; "M.t" ]);
               ]
           in
           if n <= 0 then
             leaf
           else (
             let sub = self (n / 2) in
             oneof
               [
                 leaf;
                 map2 arrow sub sub;
                 map product (list_size (int_range 2 3) sub);
                 map
                   (fun args -> tcon "u" ~args)
                   (list_size (int_range 1 3) sub);
               ]
           )))

let gen_term : Term.t G.t =
  G.(
    sized_size (int_bound 40)
    @@ fix (fun self n ->
           let leaf =
             oneof
               [
                 map var_of gen_var;
                 map const gen_const;
                 map2
                   (fun u types -> sym_of u ~types)
                   gen_fun
                   (list_size (int_bound 2) gen_type);
                 pure (Build.list []);
               ]
           in
           if n <= 0 then
             leaf
           else (
             let sub = self (n / 3) in
             let half = self (n / 2) in
             let subs lo hi = list_size (int_range lo hi) sub in
             let rows = list_size (int_range 1 3) (pair gen_label sub) in
             oneof_weighted
               [
                 1, leaf;
                 ( 6,
                   map2
                     (fun f (a, b) -> apply (sym_of f) [ a; b ])
                     gen_fun (pair half half) );
                 (* the same subterm twice, for sharing *)
                 2, map2 (fun f a -> apply (sym_of f) [ a; a ]) gen_fun half;
                 2, map2 (fun f l -> apply (sym_of f) l) gen_fun (subs 0 3);
                 1, map2 apply sub (subs 0 2);
                 1, map3 if_ sub sub sub;
                 1, map2 seq (subs 0 2) sub;
                 1, map tuple (subs 0 3);
                 1, map Build.list (subs 0 4);
                 1, map2 (fun a b -> con "::" [ a; b ]) sub half;
                 1, map (fun a -> con "Some" [ a ]) half;
                 1, map (con "C") (subs 0 3);
                 ( 1,
                   map
                     (fun l ->
                       con "M.D" ~labels:(List.map fst l) (List.map snd l))
                     rows );
                 1, map3 destruct gen_con (int_bound 2) half;
                 1, map2 is_a gen_con half;
                 1, map2 field half gen_label;
                 1, map2 tuple_field half (int_bound 2);
                 1, map2 (fun rest rows -> record ?rest rows) (option sub) rows;
                 ( 1,
                   map3
                     (fun u cases default -> case ?default u cases)
                     sub
                     (list_size (int_bound 2) (pair gen_con sub))
                     (option sub) );
               ]
           )))

let gen_options : Adapter.options G.t =
  G.(
    map2
      (fun (short, type_arguments) (sequences, sharing) ->
        { Adapter.default with short; type_arguments; sequences; sharing })
      (pair bool bool) (pair bool bool))

let gen : (Adapter.options * Adapter.value) G.t =
  G.(
    pair gen_options
      (oneof_weighted
         [
           9, map (fun t -> Adapter.Term t) gen_term;
           1, map (fun t -> Adapter.Type t) gen_type;
         ]))
