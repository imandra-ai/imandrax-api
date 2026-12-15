(** Example client for ImandraX *)

open struct
  module Prelude = struct
    module Log = (val Logs.src_log (Logs.Src.create "imandrax.api.client"))
    module API = Imandrax_api_proto
    module L_API = Imandrax_api
    module Rpool = Rpool
  end
end

include Prelude

module type FUT = sig
  type 'a t
end

module Make (Fut : FUT) = struct
  class type rpc_client = object
    method disconnect : unit -> unit
    method active : unit -> bool

    method rpc_call :
      'req 'res.
      timeout_s:float ->
      ( 'req,
        Pbrt_services.Value_mode.unary,
        'res,
        Pbrt_services.Value_mode.unary )
      Pbrt_services.Client.rpc ->
      'req ->
      'res Fut.t
    (** Generic RPC call *)
  end

  type t = {
    addr: string;
    rpc: rpc_client;
    default_timeout_s: float;  (** Default timeout for requests *)
  }
  (** A RPC client. *)

  open struct
    type client = t

    let default_default_timeout_ = 30.
  end

  let pp out (self : t) = Format.fprintf out "<imandrax-client on %s>" self.addr

  let create ?(default_timeout_s = default_default_timeout_) ~addr
      ~(rpc : #rpc_client) () : t =
    let rpc = (rpc :> rpc_client) in
    { addr; rpc; default_timeout_s }

  let[@inline] is_active (self : t) = self.rpc#active ()

  let disconnect (self : t) =
    Log.info (fun k -> k "disconnecting %a" pp self);
    self.rpc#disconnect ()

  let get_session ?timeout_s (self : t) : API.session Fut.t =
    let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
    let req =
      API.make_session_create_req
        ~api_version:L_API.Versioning.api_types_version ()
    in
    self.rpc#rpc_call ~timeout_s API.Simple.Client.create_session req

  let end_session ?timeout_s (self : t) ~(session : API.session) () : unit Fut.t
      =
    let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
    self.rpc#rpc_call ~timeout_s API.Simple.Client.end_session session

  let status ?timeout_s (self : t) : API.string_msg Fut.t =
    let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
    self.rpc#rpc_call ~timeout_s API.Simple.Client.status ()

  let eval_src ?timeout_s (self : t) ~(src : string) ~(session : API.session) ()
      : API.eval_res Fut.t =
    let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
    let arg = API.make_eval_src_req ~session ~src () in
    self.rpc#rpc_call ~timeout_s API.Simple.Client.eval_src arg

  let instance_src ?timeout_s (self : t) ~(src : string) ?hints
      ~(session : API.session) () : API.instance_res Fut.t =
    let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
    let arg = API.make_instance_src_req ~session ?hints ~src () in
    self.rpc#rpc_call ~timeout_s API.Simple.Client.instance_src arg

  let verify_src ?timeout_s (self : t) ~(src : string) ?hints
      ~(session : API.session) () : API.verify_res Fut.t =
    let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
    let arg = API.make_verify_src_req ~session ?hints ~src () in
    self.rpc#rpc_call ~timeout_s API.Simple.Client.verify_src arg

  let verify_name ?timeout_s (self : t) ~(name : string) ?hints
      ~(session : API.session) () : API.verify_res Fut.t =
    let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
    let arg = API.make_verify_name_req ~session ?hints ~name () in
    self.rpc#rpc_call ~timeout_s API.Simple.Client.verify_name arg

  let test_src ?timeout_s (self : t) ~(src : string) ?seed
      ~(session : API.session) () : API.test_res Fut.t =
    let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
    let arg = API.make_test_src_req ~session ?seed ~src () in
    self.rpc#rpc_call ~timeout_s API.Simple.Client.test_src arg

  let qcheck_src ?timeout_s (self : t) ~(src : string) ?seed
      ~(session : API.session) () : API.test_res Fut.t =
    test_src ?timeout_s self ~src ?seed ~session ()

  let test_name ?timeout_s (self : t) ~(name : string) ?seed
      ~(session : API.session) () : API.test_res Fut.t =
    let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
    let arg = API.make_test_name_req ~session ?seed ~name () in
    self.rpc#rpc_call ~timeout_s API.Simple.Client.test_name arg

  let qcheck_name ?timeout_s (self : t) ~(name : string) ?seed
      ~(session : API.session) () : API.test_res Fut.t =
    test_name ?timeout_s self ~name ?seed ~session ()

  let instance_name ?timeout_s (self : t) ~(name : string) ?hints
      ~(session : API.session) () : API.instance_res Fut.t =
    let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
    let arg = API.make_instance_name_req ~session ?hints ~name () in
    self.rpc#rpc_call ~timeout_s API.Simple.Client.instance_name arg

  let decompose ?timeout_s (self : t) ~(name : string) ?assuming ?(basis = [])
      ?(rule_specs = []) ?(prune = true) ?ctx_simp ?lift_bool ?algorithm
      ?string_results ?compute_timeout ~(session : API.session) () :
      API.decompose_res Fut.t =
    let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
    let arg =
      API.make_decompose_req ~session ~name ?assuming ~basis ?lift_bool
        ?algorithm ?ctx_simp ~rule_specs ~prune ?string_results
        ?timeout:compute_timeout ()
    in
    self.rpc#rpc_call ~timeout_s API.Simple.Client.decompose arg

  let decompose_full ?timeout_s (self : t)
      ~(decomp : API.decompose_req_full_decomp) ?string_results ?compute_timeout
      ~(session : API.session) () : API.decompose_res Fut.t =
    let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
    let arg =
      API.make_decompose_req_full ~session ~decomp ?string_results
        ?timeout:compute_timeout ()
    in
    self.rpc#rpc_call ~timeout_s API.Simple.Client.decompose_full arg

  let typecheck ?timeout_s (self : t) ~(src : string) ~(session : API.session)
      () : API.typecheck_res Fut.t =
    let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
    let arg = API.make_typecheck_req ~session ~src () in
    self.rpc#rpc_call ~timeout_s API.Simple.Client.typecheck arg

  let get_decls ?timeout_s (self : t) ~(names : string list) ?str
      ~(session : API.session) () : API.get_decls_res Fut.t =
    let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
    let arg = API.make_get_decls_req ~session ~name:names ?str () in
    self.rpc#rpc_call ~timeout_s API.Simple.Client.get_decls arg

  let list_artifacts ?timeout_s (self : t) ~(task : API.task_id) () :
      API.artifact_list_result Fut.t =
    let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
    let arg = API.make_artifact_list_query ~task_id:task () in
    self.rpc#rpc_call ~timeout_s API.Eval.Client.list_artifacts arg

  let get_artifact_zip ?timeout_s (self : t) ~(task : API.task_id)
      ~(kind : string) () : API.artifact_zip_result Fut.t =
    let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
    let arg = API.make_artifact_get_query ~task_id:task ~kind () in
    self.rpc#rpc_call ~timeout_s API.Eval.Client.get_artifact_zip arg

  let get_artifact ?timeout_s (self : t) ~(task : API.task_id) ~(kind : string)
      () : API.artifact_result Fut.t =
    let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
    let arg = API.make_artifact_get_query ~task_id:task ~kind () in
    self.rpc#rpc_call ~timeout_s API.Eval.Client.get_artifact arg

  let oneshot ?timeout_s (self : t) ~(input : string) () : API.oneshot_res Fut.t
      =
    let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
    let arg = API.make_oneshot_req ~input ~timeout:timeout_s () in
    self.rpc#rpc_call ~timeout_s:(timeout_s +. 2.) API.Simple.Client.oneshot arg

  module System = struct
    (** GC statistics *)
    let gc_stats ?timeout_s (self : t) : API.gc_stats Fut.t =
      let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
      self.rpc#rpc_call ~timeout_s API.System.Client.gc_stats ()

    let release_memory ?timeout_s (self : t) : API.gc_stats Fut.t =
      let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
      self.rpc#rpc_call ~timeout_s API.System.Client.release_memory ()

    let version ?timeout_s (self : t) : API.version_response Fut.t =
      let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
      self.rpc#rpc_call ~timeout_s API.System.Client.version ()

    let shutdown ?timeout_s (self : t) : unit Fut.t =
      let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
      self.rpc#rpc_call ~timeout_s API.System.Client.shutdown ()
  end

  module Session = struct
    type t = API.session

    let create ?timeout_s (self : client) : t Fut.t =
      let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
      self.rpc#rpc_call ~timeout_s API.SessionManager.Client.create_session
      @@ API.make_session_create
           ~api_version:Imandrax_api.Versioning.api_types_version ~po_check:true
           ()

    let open_ ?timeout_s (self : client) (sesh : t) : unit Fut.t =
      let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
      self.rpc#rpc_call ~timeout_s API.SessionManager.Client.open_session
      @@ API.make_session_open
           ~api_version:Imandrax_api.Versioning.api_types_version ~id:sesh ()

    let delete ?timeout_s (self : client) (sesh : API.session) : unit Fut.t =
      let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
      self.rpc#rpc_call ~timeout_s API.SessionManager.Client.end_session sesh

    let keep_alive ?timeout_s (self : client) sesh : unit Fut.t =
      let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
      self.rpc#rpc_call ~timeout_s API.SessionManager.Client.keep_session_alive
        sesh
  end

  (** Evaluating code *)
  module Eval = struct
    type res = API.code_snippet_eval_result

    let eval_code ?timeout_s (self : client) ~session ~code () : res Fut.t =
      let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
      let code = API.make_code_snippet ~code ~session () in
      self.rpc#rpc_call ~timeout_s API.Eval.Client.eval_code_snippet code

    let parse_term ?timeout_s (self : client) ~session ~code () :
        API.artifact_result Fut.t =
      let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
      let code = API.make_code_snippet ~code ~session () in
      self.rpc#rpc_call ~timeout_s API.Eval.Client.parse_term code

    let parse_type ?timeout_s (self : client) ~session ~code () :
        API.artifact_result Fut.t =
      let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
      let code = API.make_code_snippet ~code ~session () in
      self.rpc#rpc_call ~timeout_s API.Eval.Client.parse_type code
  end

  module Artifact = struct
    let list_artifacts ?timeout_s (self : client) (t : API.task_id) :
        API.artifact_list_result Fut.t =
      let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
      let q = API.make_artifact_list_query ~task_id:t () in
      self.rpc#rpc_call ~timeout_s API.Eval.Client.list_artifacts q

    let get_artifact ?timeout_s (self : client) ~(kind : string)
        (t : API.task_id) : API.artifact_result Fut.t =
      let timeout_s = Option.value ~default:self.default_timeout_s timeout_s in
      let q = API.make_artifact_get_query ~task_id:t ~kind () in
      self.rpc#rpc_call ~timeout_s API.Eval.Client.get_artifact q
  end
end

module Fut_blocking = struct
  type 'a t = 'a
end

(** Blocking style RPC *)
module Blocking = struct
  include Prelude
  include Make (Fut_blocking)
end

module Standard_endpoints = struct
  let headers = [ "x-api-version", Imandrax_api.Versioning.api_types_version ]
  let url_dev = "https://api.dev.imandracapital.com/internal/imandrax/"
  let url_prod = "https://api.imandra.ai/internal/imandrax/"
end
