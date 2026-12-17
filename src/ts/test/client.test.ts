import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import {
  ApiVersionMismatchError,
  Client,
  ClientClosedError,
  EndSessionError,
  ServerError,
  TwirpError,
  UnexpectedResponseError,
  urlProd,
} from "../lib/index.js";
import * as decomp from "../lib/decomp.js";
import { taskOfRaw } from "../lib/internal/tasks.js";
import * as apiPb from "../lib/raw/proto/api.js";
import * as sessionPb from "../lib/raw/proto/session.js";
import * as simplePb from "../lib/raw/proto/simple_api.js";
import * as systemPb from "../lib/raw/proto/system.js";
import * as taskPb from "../lib/raw/proto/task.js";
import * as utilsPb from "../lib/raw/proto/utils.js";
import { version } from "../lib/version.js";
import { FakeServer, ok, twirpError } from "./fake_server.js";

let server: FakeServer;

beforeEach(() => {
  server = new FakeServer();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const SIMPLE = "imandrax.simple.Simple";
const OPEN = "imandrax.session.SessionManager/open_session";

describe("connect", () => {
  test("creates a session, with auth and version headers", async () => {
    server.withSessions("s1");
    const c = await Client.connect({ apiKey: "key", authToken: "token" });
    expect(c.sessionId).toBe("s1");

    const [req] = server.calls(`${SIMPLE}/create_session`);
    // `<url><prefix>/<service>/<method>`
    expect(req!.url).toBe(`${urlProd}/api/v1/${SIMPLE}/create_session`);
    expect(req!.headers.get("content-type")).toBe("application/protobuf");
    expect(req!.headers.get("x-api-version")).toBe(version);
    // `apiKey` wins over `authToken`
    expect(req!.headers.get("authorization")).toBe("Bearer key");
    expect(server.body(`${SIMPLE}/create_session`, simplePb.SessionCreateReq)).toEqual({
      apiVersion: version,
    });
  });

  test("uses authToken without apiKey, and the given url and prefix", async () => {
    server.withSessions();
    await Client.connect({ url: "http://localhost:1234", serverPathPrefix: "/x", authToken: "t" });
    const [req] = server.calls(`${SIMPLE}/create_session`);
    expect(req!.url).toBe(`http://localhost:1234/x/${SIMPLE}/create_session`);
    expect(req!.headers.get("authorization")).toBe("Bearer t");
  });

  test("sends no authorization header without credentials", async () => {
    server.withSessions();
    await Client.connect();
    expect(server.requests[0]!.headers.has("authorization")).toBe(false);
  });

  test("an invalid_argument on create_session is an API version mismatch", async () => {
    server.on(`${SIMPLE}/create_session`, () => twirpError(400, "invalid_argument", "bad version"));
    const err = await Client.connect().catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiVersionMismatchError);
    expect((err as Error).cause).toBeInstanceOf(TwirpError);
  });

  test("an invalid_argument on open_session is an API version mismatch", async () => {
    server.on(OPEN, () => twirpError(400, "invalid_argument", "bad version"));
    const err = await Client.connect({ sessionId: "old" }).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiVersionMismatchError);
    expect((err as Error).cause).toBeInstanceOf(TwirpError);
  });

  describe("a gateway 404 for an unknown API version", () => {
    const fault = () => ({ status: 404, text: "fault filter abort" });
    const mismatch = async (opts: Parameters<typeof Client.connect>[0]) => {
      const err = await Client.connect(opts).catch((e: unknown) => e);
      expect(err).toBeInstanceOf(ApiVersionMismatchError);
      expect((err as Error).message).toContain("check the URL");
      expect((err as Error).cause).toMatchObject({ code: "bad_route" });
      expect((err as Error).cause).toBeInstanceOf(TwirpError);
    };

    test("on create_session", async () => {
      server.on(`${SIMPLE}/create_session`, fault);
      await mismatch({});
    });

    test("on open_session", async () => {
      server.on(OPEN, fault);
      await mismatch({ sessionId: "old" });
    });

    test("on open_session with createIfNotFound", async () => {
      server.withSessions().on(OPEN, fault);
      await mismatch({ sessionId: "old", createIfNotFound: true });
    });

    test("is a plain TwirpError on other calls", async () => {
      server.withSessions().on(`${SIMPLE}/status`, fault);
      const c = await Client.connect();
      const err = await c.status().catch((e: unknown) => e);
      expect(err).toBeInstanceOf(TwirpError);
      expect(err).toMatchObject({ code: "bad_route" });
    });
  });

  test("reopens a session", async () => {
    server.on("imandrax.session.SessionManager/open_session", () => ok(utilsPb.Empty, {}));
    const c = await Client.connect({ sessionId: "old" });
    expect(c.sessionId).toBe("old");
    expect(
      server.body("imandrax.session.SessionManager/open_session", sessionPb.SessionOpen),
    ).toEqual({
      id: { id: "old" },
      apiVersion: version,
    });
    expect(server.calls(`${SIMPLE}/create_session`)).toHaveLength(0);
  });

  test("a missing session is recreated only with createIfNotFound", async () => {
    server
      .withSessions("new")
      .on("imandrax.session.SessionManager/open_session", () =>
        twirpError(500, "internal", "Unknown session old"),
      );
    await expect(Client.connect({ sessionId: "old" })).rejects.toBeInstanceOf(TwirpError);
    const c = await Client.connect({ sessionId: "old", createIfNotFound: true });
    expect(c.sessionId).toBe("new");
  });

  test("other open_session errors are not recreated", async () => {
    server
      .withSessions("new")
      .on("imandrax.session.SessionManager/open_session", () =>
        twirpError(403, "permission_denied", "no"),
      );
    await expect(
      Client.connect({ sessionId: "old", createIfNotFound: true }),
    ).rejects.toMatchObject({ code: "permission_denied" });
  });
});

describe("close", () => {
  test("ends the session once; later calls throw ClientClosedError", async () => {
    server.withSessions("s1");
    const c = await Client.connect();
    await c.close();
    await c.close();
    expect(server.body(`${SIMPLE}/end_session`, sessionPb.Session)).toEqual({ id: "s1" });
    expect(c.closed).toBe(true);
    await expect(c.status()).rejects.toBeInstanceOf(ClientClosedError);
  });

  test("concurrent calls end the session once", async () => {
    server.withSessions("s1");
    const c = await Client.connect();
    await Promise.all([c.close(), c.close()]);
    expect(server.calls(`${SIMPLE}/end_session`)).toHaveLength(1);
    expect(c.closed).toBe(true);
  });

  test("a failure to end the session is an EndSessionError, and the client is closed", async () => {
    server
      .withSessions("s1")
      .on(`${SIMPLE}/end_session`, () => twirpError(500, "internal", "boom"));
    const c = await Client.connect();
    const err = await c.close().catch((e: unknown) => e);
    expect(err).toBeInstanceOf(EndSessionError);
    expect((err as EndSessionError).sessionId).toBe("s1");
    expect(c.closed).toBe(true);
  });

  test("an aborted close leaves the client open, and can be retried", async () => {
    let answer: () => void = () => {};
    server.withSessions("s1").on(
      `${SIMPLE}/end_session`,
      () =>
        new Promise((resolve) => {
          answer = () => resolve(ok(utilsPb.Empty, {}));
        }),
    );
    const c = await Client.connect();
    const ctl = new AbortController();
    const closing = c.close({ signal: ctl.signal });
    // calls made while closing do not reach the server
    await expect(c.status()).rejects.toBeInstanceOf(ClientClosedError);
    ctl.abort(new Error("stop"));
    await expect(closing).rejects.toThrow("stop");
    expect(c.closed).toBe(false);

    const retry = c.close();
    answer();
    await retry;
    expect(c.closed).toBe(true);
    expect(server.calls(`${SIMPLE}/end_session`)).toHaveLength(2);
  });

  test("await using ends the session, keeping the body's error", async () => {
    server
      .withSessions("s1")
      .on(`${SIMPLE}/end_session`, () => twirpError(500, "internal", "boom"));
    const body = new Error("body failed");
    const err = await (async () => {
      await using _c = await Client.connect();
      throw body;
    })().catch((e: unknown) => e);
    // the body's error, with the failure to end the session attached. Node 22
    // has no `SuppressedError` global (TS supplies its own), so match by name.
    expect(err).toBeInstanceOf(Error);
    expect((err as Error).name).toBe("SuppressedError");
    expect((err as SuppressedError).suppressed).toBe(body);
    expect((err as SuppressedError).error).toBeInstanceOf(EndSessionError);
  });
});

describe("transport", () => {
  test("maps Twirp JSON errors", async () => {
    server.withSessions().on(`${SIMPLE}/status`, () => twirpError(404, "not_found", "nope"));
    const c = await Client.connect();
    const err = (await c.status().catch((e: unknown) => e)) as TwirpError;
    expect(err).toBeInstanceOf(TwirpError);
    expect([err.code, err.msg, err.status]).toEqual(["not_found", "nope", 404]);
  });

  test("maps errors from intermediaries", async () => {
    server.withSessions().on(`${SIMPLE}/status`, () => ({
      status: 503,
      text: "<html>down</html>",
      statusText: "Unavailable",
    }));
    const c = await Client.connect();
    const err = (await c.status().catch((e: unknown) => e)) as TwirpError;
    expect(err.code).toBe("unavailable");
    expect(err.status).toBe(503);
    expect(err.meta).toMatchObject({
      http_error_from_intermediary: "true",
      status_code: "503",
      body: "<html>down</html>",
    });
  });

  test("a timeout is deadline_exceeded", async () => {
    server.withSessions().on(`${SIMPLE}/status`, () => new Promise(() => {}));
    const c = await Client.connect();
    await expect(c.status({ timeoutMs: 20 })).rejects.toMatchObject({ code: "deadline_exceeded" });
  });

  test("the client's timeoutMs applies to calls without their own", async () => {
    server.withSessions().on(`${SIMPLE}/status`, () => new Promise(() => {}));
    const c = await Client.connect({ timeoutMs: 20 });
    await expect(c.status()).rejects.toMatchObject({ code: "deadline_exceeded" });
  });

  test("timeoutMs Infinity, or longer than a timer allows, is no timeout", async () => {
    const slow = () =>
      new Promise<ReturnType<typeof ok>>((resolve) =>
        setTimeout(() => resolve(ok(utilsPb.StringMsg, { msg: "ok" })), 50),
      );
    server.withSessions().on(`${SIMPLE}/status`, slow);
    const c = await Client.connect({ timeoutMs: 20 });
    expect(await c.status({ timeoutMs: Infinity })).toBe("ok");
    // `AbortSignal.timeout` would overflow this to 1 ms
    expect(await c.status({ timeoutMs: 3_000_000_000 })).toBe("ok");
    const d = await Client.connect({ timeoutMs: Infinity });
    expect(await d.status()).toBe("ok");
  });

  test("a fractional timeoutMs is rounded up", async () => {
    server.withSessions().on(`${SIMPLE}/status`, () => ok(utilsPb.StringMsg, { msg: "ok" }));
    const c = await Client.connect({ timeoutMs: 1000.5 });
    expect(await c.status({ timeoutMs: 1000.5 })).toBe("ok");
  });

  test.each([0, -1, NaN])("timeoutMs %s is a RangeError", async (timeoutMs) => {
    server.withSessions().on(`${SIMPLE}/status`, () => ok(utilsPb.StringMsg, { msg: "ok" }));
    await expect(Client.connect({ timeoutMs })).rejects.toThrow(RangeError);
    expect(server.requests).toHaveLength(0);
    const c = await Client.connect();
    await expect(c.status({ timeoutMs })).rejects.toThrow(/timeoutMs/);
    expect(server.calls(`${SIMPLE}/status`)).toHaveLength(0);
  });

  test("an abort rejects with the signal's reason", async () => {
    server.withSessions().on(`${SIMPLE}/status`, () => new Promise(() => {}));
    const c = await Client.connect();
    const ac = new AbortController();
    const reason = new Error("stop");
    const p = c.status({ signal: ac.signal });
    ac.abort(reason);
    await expect(p).rejects.toBe(reason);
  });

  test("makes every request with the given fetch", async () => {
    server.withSessions().on(`${SIMPLE}/status`, () => ok(utilsPb.StringMsg, { msg: "ok" }));
    const urls: string[] = [];
    const myFetch: typeof fetch = (input, init) => {
      urls.push(String(input));
      return fetch(input, init);
    };
    const c = await Client.connect({ fetch: myFetch });
    expect(await c.status()).toBe("ok");
    await c.close();
    expect(urls.map((u) => new URL(u).pathname.split("/").at(-1))).toEqual([
      "create_session",
      "status",
      "end_session",
    ]);
  });

  test("a network failure is unavailable", async () => {
    server.withSessions();
    const c = await Client.connect();
    vi.stubGlobal("fetch", async () => {
      throw new TypeError("fetch failed");
    });
    await expect(c.status()).rejects.toMatchObject({ code: "unavailable" });
  });

  test("sends back cookies the server set", async () => {
    server
      .on(`${SIMPLE}/create_session`, () =>
        ok(sessionPb.Session, { id: "s" }, { "set-cookie": "affinity=abc; Path=/; HttpOnly" }),
      )
      .on(`${SIMPLE}/status`, () => ok(utilsPb.StringMsg, { msg: "ok" }));
    const c = await Client.connect();
    expect(await c.status()).toBe("ok");
    expect(server.calls(`${SIMPLE}/status`)[0]!.headers.get("cookie")).toBe("affinity=abc");
  });

  test.each([
    ["Max-Age=0", "affinity=; Max-Age=0"],
    ["a past Expires", "affinity=; Expires=Thu, 01 Jan 1970 00:00:00 GMT"],
    [
      "Max-Age over a future Expires",
      "affinity=x; Expires=Fri, 01 Jan 2100 00:00:00 GMT; Max-Age=0",
    ],
  ])("stops sending a cookie the server deletes with %s", async (_name, deletion) => {
    let n = 0;
    server
      .on(`${SIMPLE}/create_session`, () =>
        ok(sessionPb.Session, { id: "s" }, { "set-cookie": "affinity=abc; Path=/" }),
      )
      .on(`${SIMPLE}/status`, () =>
        ok(utilsPb.StringMsg, { msg: "ok" }, n++ === 0 ? { "set-cookie": deletion } : undefined),
      );
    const c = await Client.connect();
    await c.status();
    await c.status();
    const [first, second] = server.calls(`${SIMPLE}/status`);
    expect(first!.headers.get("cookie")).toBe("affinity=abc");
    expect(second!.headers.get("cookie")).toBeNull();
  });

  test("does not follow redirects", async () => {
    server.withSessions("s");
    const c = await Client.connect();
    const inits: RequestInit[] = [];
    vi.stubGlobal("fetch", async (_url: string, init: RequestInit) => {
      inits.push(init);
      return new Response(null, { status: 302, headers: { location: "https://login.example/" } });
    });
    await expect(c.status()).rejects.toMatchObject({
      code: "internal",
      status: 302,
      meta: { location: "https://login.example/" },
    });
    expect(inits[0]!.redirect).toBe("manual");
  });

  test("reports a browser's opaque redirect as a redirect", async () => {
    server.withSessions("s");
    const c = await Client.connect();
    // what a browser's `fetch` returns for `redirect: "manual"`; Node's `Response` cannot be built
    // with this type
    const opaque = new Response(null, { status: 200 });
    Object.defineProperties(opaque, {
      type: { value: "opaqueredirect" },
      status: { value: 0 },
    });
    vi.stubGlobal("fetch", async () => opaque);
    await expect(c.status()).rejects.toMatchObject({
      code: "internal",
      msg: "unexpected HTTP redirect received",
    });
  });

  test("a 200 response that does not decode is a TwirpError", async () => {
    // a truncated body: field 1 claims 5 bytes, and 1 follows
    server
      .withSessions("s")
      .on(`${SIMPLE}/status`, () => ({ message: new Uint8Array([0x0a, 0x05, 0x61]) }));
    const c = await Client.connect();
    await expect(c.status()).rejects.toThrow(TwirpError);
    await expect(c.status()).rejects.toMatchObject({ code: "internal", status: 200 });
  });
});

describe("requests", () => {
  test("an option that cannot be encoded is a RangeError naming it, and sends nothing", async () => {
    server.withSessions();
    const c = await Client.connect();
    const cases: [() => Promise<unknown>, RegExp][] = [
      [() => c.decompose("f", { computeTimeout: 1.5 }), /decompose: computeTimeout/],
      [() => c.decompose("f", { computeTimeout: 2 ** 31 }), /decompose: computeTimeout/],
      [
        () => c.decomposeFull(decomp.byName("f"), { computeTimeout: 1.5 }),
        /decomposeFull: computeTimeout/,
      ],
      [() => c.testSrc("fun x -> x + 1 > x", { seed: 1.5 }), /testSrc: seed/],
      [() => c.testName("p", { seed: 2 ** 53 }), /testName: seed/],
    ];
    for (const [f, msg] of cases) {
      const err = await f().catch((e: unknown) => e);
      expect(err).toBeInstanceOf(RangeError);
      expect((err as Error).message).toMatch(msg);
    }
    expect(server.requests.map((r) => r.path.split("/").at(-1))).toEqual(["create_session"]);
  });

  test("evalSrc leaves unset options unset", async () => {
    server
      .withSessions("s")
      .on(`${SIMPLE}/eval_src`, () => ok(simplePb.EvalRes, simplePb.EvalRes.fromPartial({})));
    const c = await Client.connect();
    await c.evalSrc("let x = 1");
    expect(server.body(`${SIMPLE}/eval_src`, simplePb.EvalSrcReq)).toEqual({
      session: { id: "s" },
      src: "let x = 1",
      asyncOnly: undefined,
      taskFilter: [],
    });
  });

  test("evalSrc sends its options", async () => {
    server
      .withSessions("s")
      .on(`${SIMPLE}/eval_src`, () => ok(simplePb.EvalRes, simplePb.EvalRes.fromPartial({})));
    const c = await Client.connect();
    await c.evalSrc("x", { asyncOnly: false, taskFilter: ["*f*"] });
    expect(server.body(`${SIMPLE}/eval_src`, simplePb.EvalSrcReq)).toMatchObject({
      asyncOnly: false,
      taskFilter: ["*f*"],
    });
  });

  test("decompose sends its options", async () => {
    server
      .withSessions("s")
      .on(`${SIMPLE}/decompose`, () =>
        ok(simplePb.DecomposeRes, simplePb.DecomposeRes.fromPartial({})),
      );
    const c = await Client.connect();
    const res = await c.decompose("f", {
      assuming: "g",
      basis: ["h"],
      ruleSpecs: ["r"],
      prune: true,
      ctxSimp: false,
      liftBool: "nestedEqualities",
      stringResults: true,
      computeTimeout: 5,
    });
    expect(res.success).toBe(false);
    expect(server.body(`${SIMPLE}/decompose`, simplePb.DecomposeReq)).toEqual({
      session: { id: "s" },
      name: "f",
      assuming: "g",
      basis: ["h"],
      ruleSpecs: ["r"],
      prune: true,
      ctxSimp: false,
      liftBool: simplePb.LiftBool.NestedEqualities,
      stringResults: true,
      timeout: 5,
    });
  });

  test("decomposeFull sends the request tree", async () => {
    server
      .withSessions("s")
      .on(`${SIMPLE}/decompose_full`, () =>
        ok(simplePb.DecomposeRes, simplePb.DecomposeRes.fromPartial({})),
      );
    const c = await Client.connect();
    const d = decomp.let_(
      { base: decomp.byName("f", { prune: true, liftBool: "all" }) },
      decomp.merge(
        decomp.prune(decomp.get("base")),
        decomp.combine(decomp.compoundMerge(decomp.get("base"), decomp.byName("g"))),
      ),
    );
    await c.decomposeFull(d, { computeTimeout: 3 });
    const req = server.body(`${SIMPLE}/decompose_full`, simplePb.DecomposeReqFull);
    expect(req.timeout).toBe(3);
    expect(req.decomp).toEqual(d);
    expect(req.decomp?.set?.bindings[0]?.d?.byName).toMatchObject({
      name: "f",
      prune: true,
      liftBool: simplePb.LiftBool.All,
      ctxSimp: undefined,
    });
  });

  test("test, verify and instance requests", async () => {
    server
      .withSessions("s")
      .on(`${SIMPLE}/test_src`, () => ok(simplePb.TestRes, simplePb.TestRes.fromPartial({})))
      .on(`${SIMPLE}/verify_name`, () => ok(simplePb.VerifyRes, simplePb.VerifyRes.fromPartial({})))
      .on(`${SIMPLE}/instance_src`, () =>
        ok(simplePb.InstanceRes, simplePb.InstanceRes.fromPartial({})),
      );
    const c = await Client.connect();
    await c.testSrc("fun x -> x > 0", { seed: 7 });
    await c.verifyName("p", { hints: "[@@by auto]" });
    await c.instanceSrc("fun x -> x > 0");
    expect(server.body(`${SIMPLE}/test_src`, simplePb.TestSrcReq)).toEqual({
      session: { id: "s" },
      src: "fun x -> x > 0",
      seed: 7,
    });
    expect(server.body(`${SIMPLE}/verify_name`, simplePb.VerifyNameReq)).toEqual({
      session: { id: "s" },
      name: "p",
      hints: "[@@by auto]",
    });
    expect(server.body(`${SIMPLE}/instance_src`, simplePb.InstanceSrcReq).hints).toBeUndefined();
  });

  test("oneshot is sessionless", async () => {
    server
      .withSessions()
      .on(`${SIMPLE}/oneshot`, () =>
        ok(
          simplePb.OneshotRes,
          simplePb.OneshotRes.fromPartial({ results: ["r"], stats: { time: 1.5 } }),
        ),
      );
    const c = await Client.connect();
    const res = await c.oneshot("1 + 1", { computeTimeout: 2.5 });
    expect([res.results, res.timeS]).toEqual([["r"], 1.5]);
    expect(server.body(`${SIMPLE}/oneshot`, simplePb.OneshotReq)).toEqual({
      input: "1 + 1",
      timeout: 2.5,
    });
  });

  test("typecheck decodes the types from JSON", async () => {
    server
      .withSessions()
      .on(`${SIMPLE}/typecheck`, () =>
        ok(
          simplePb.TypecheckRes,
          simplePb.TypecheckRes.fromPartial({ success: true, types: '[{"name":"f"}]' }),
        ),
      );
    const c = await Client.connect();
    const res = await c.typecheck("let f x = x");
    expect(res.success).toBe(true);
    expect(res.types).toEqual([{ name: "f" }]);
  });

  test("typecheck types that are not JSON are an UnexpectedResponseError", async () => {
    server
      .withSessions()
      .on(`${SIMPLE}/typecheck`, () =>
        ok(simplePb.TypecheckRes, simplePb.TypecheckRes.fromPartial({ types: "[{" })),
      );
    const c = await Client.connect();
    const err = await c.typecheck("let f x = x").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(UnexpectedResponseError);
    expect((err as Error).cause).toBeInstanceOf(SyntaxError);
  });

  test("version", async () => {
    server
      .withSessions()
      .on("imandrax.system.System/version", () => ok(systemPb.VersionResponse, { version: "1.2" }));
    const c = await Client.connect();
    const v = await c.version();
    expect([v.version, v.gitVersion]).toEqual(["1.2", undefined]);
  });

  test("keepSessionAlive sends the session", async () => {
    server
      .withSessions("s")
      .on("imandrax.session.SessionManager/keep_session_alive", () => ok(utilsPb.Empty, {}));
    const c = await Client.connect();
    await c.keepSessionAlive();
    expect(
      server.body("imandrax.session.SessionManager/keep_session_alive", sessionPb.Session),
    ).toEqual({
      id: "s",
    });
  });

  test("artifact errors are ServerErrors", async () => {
    server
      .withSessions()
      .on("imandrax.api.Eval/get_artifact", () =>
        ok(apiPb.ArtifactResult, {
          error: {
            kind: '{ Kind.name = "NotFound" }',
            msg: { msg: "no such artifact", locs: [] },
            stack: [],
          },
        }),
      )
      .on("imandrax.api.Eval/list_artifacts", () =>
        ok(apiPb.ArtifactListResult, { ok: { kinds: ["po_task", "po_res"] } }),
      );
    const c = await Client.connect();
    const task = taskOfRaw({ id: { id: "t1" }, kind: taskPb.TaskKind.TASK_CHECK_PO }, c);
    expect(await c.listArtifacts(task)).toEqual(["po_task", "po_res"]);
    const err = (await c.getArtifact(task, "po_task").catch((e: unknown) => e)) as ServerError;
    expect(err).toBeInstanceOf(ServerError);
    expect(String(err.error)).toBe("NotFound: no such artifact");
    expect(server.body("imandrax.api.Eval/get_artifact", apiPb.ArtifactGetQuery)).toEqual({
      taskId: { id: "t1" },
      kind: "po_task",
    });
  });
});
