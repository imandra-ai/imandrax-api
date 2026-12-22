(** A client's printer, running as a child process: one request line at a time
    on its stdin, one reply line each on its stdout. *)

type options = {
  short: bool;  (** short uid names, rather than full ones *)
  width: int option;
  type_arguments: bool;
  sequences: bool;
  sharing: bool;
}

val default : options
(** The defaults of the spec *)

val show_options : options -> string

type value =
  | Term of Build.Term.t
  | Type of Build.Type.t

type t = private {
  name: string;
  command: string;
  mutable channels: in_channel * out_channel;
}

val start : name:string -> string -> t
(** Start a shell command line. *)

val print : t -> options -> value -> (string, string) result
(** What the client prints for a value. It is an [Error] if the adapter dies,
    which also restarts it, or does not follow the protocol. *)

val stop : t -> unit
