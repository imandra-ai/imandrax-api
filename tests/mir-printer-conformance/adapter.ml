type options = {
  short: bool;
  width: int option;
  type_arguments: bool;
  sequences: bool;
  sharing: bool;
}

let default : options =
  {
    short = false;
    width = None;
    type_arguments = false;
    sequences = true;
    sharing = false;
  }

let show_options (o : options) : string =
  let flag b s =
    if b then
      [ s ]
    else
      []
  in
  let all =
    flag o.short "short"
    @ Option.to_list (Option.map (Printf.sprintf "width=%d") o.width)
    @ flag o.type_arguments "type_arguments"
    @ flag (not o.sequences) "no_sequences"
    @ flag o.sharing "sharing"
  in
  if all = [] then
    "default"
  else
    String.concat "," all

type value =
  | Term of Build.Term.t
  | Type of Build.Type.t

type t = {
  name: string;
  command: string;
  mutable channels: in_channel * out_channel;
}

let spawn (command : string) : in_channel * out_channel =
  Unix.open_process ("exec " ^ command)

let start ~(name : string) (command : string) : t =
  (* writing to an adapter that died must raise, not kill this program *)
  Sys.set_signal Sys.sigpipe Sys.Signal_ignore;
  { name; command; channels = spawn command }

let stop (self : t) : unit =
  try ignore (Unix.close_process self.channels : Unix.process_status)
  with Sys_error _ | Unix.Unix_error _ -> ()

let to_hex (s : string) : string =
  String.concat ""
    (List.map
       (fun c -> Printf.sprintf "%02x" (Char.code c))
       (List.of_seq (String.to_seq s)))

let of_hex (s : string) : string =
  if String.length s mod 2 <> 0 then failwith "not hex";
  String.init
    (String.length s / 2)
    (fun i -> Char.chr (int_of_string ("0x" ^ String.sub s (2 * i) 2)))

let print (self : t) (o : options) (v : value) : (string, string) result =
  let kind, bytes =
    let encode = Imandrakit_twine.Encode.encode_to_string in
    match v with
    | Term t -> "term", encode Build.Term.to_twine t
    | Type t -> "type", encode Build.Type.to_twine t
  in
  let from_adapter, to_adapter = self.channels in
  match
    Printf.fprintf to_adapter "%s %s %s\n%!" kind (show_options o)
      (to_hex bytes);
    input_line from_adapter
  with
  | exception (End_of_file | Sys_error _) ->
    stop self;
    self.channels <- spawn self.command;
    Error (self.name ^ " exited without replying, see its error above")
  | line ->
    (match of_hex line with
    | s -> Ok s
    | exception Failure _ ->
      Error (Printf.sprintf "%s replied %S, which is not hex" self.name line))
