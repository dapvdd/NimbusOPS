import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiFailure, API_TIMEOUT_MS } from "./client";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

function json(status: number, body: unknown) {
  return { ok: status >= 200 && status < 300, status, json: async () => body };
}

describe("CSRF stale-token retry", () => {
  it("refreshes the token once and retries a mutating request rejected for CSRF", async () => {
    const calls: { url: string; init?: RequestInit }[] = [];
    let posts = 0;
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url: String(url), init });
      if (String(url).endsWith("/operators/session/csrf")) return json(200, { csrf_token: "fresh-token" });
      posts += 1;
      if (posts === 1) return json(403, { error: { code: "CSRF_TOKEN_INVALID", message: "CSRF token invalid" } });
      return json(200, { operation_id: "op-1" });
    }));

    const result = await api.startApp("dep-1");
    expect(result.operation_id).toBe("op-1");
    expect(posts).toBe(2);
    const postCalls = calls.filter((c) => c.init?.method === "POST");
    expect((postCalls[1].init?.headers as Record<string, string>)["X-CSRF-Token"]).toBe("fresh-token");
    expect(calls.filter((c) => c.url.endsWith("/operators/session/csrf"))).toHaveLength(1);
  });

  it("does not loop: a second CSRF rejection is surfaced", async () => {
    let posts = 0;
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (String(url).endsWith("/operators/session/csrf")) return json(200, { csrf_token: "fresh-token" });
      posts += 1;
      return json(403, { error: { code: "CSRF_TOKEN_INVALID", message: "CSRF token invalid" } });
    }));
    await expect(api.startApp("dep-1")).rejects.toMatchObject({ status: 403, code: "CSRF_TOKEN_INVALID" });
    expect(posts).toBe(2);
  });

  it("does not retry structured authorization failures", async () => {
    let posts = 0;
    let csrfCalls = 0;
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (String(url).endsWith("/operators/session/csrf")) { csrfCalls += 1; return json(200, { csrf_token: "t" }); }
      posts += 1;
      return json(403, { error: { code: "OPERATOR_FORBIDDEN", message: "ADMIN role required" } });
    }));
    await expect(api.startApp("dep-1")).rejects.toMatchObject({ status: 403, code: "OPERATOR_FORBIDDEN" });
    expect(posts).toBe(1);
    expect(csrfCalls).toBe(0);
  });

  it("does not retry reads", async () => {
    let gets = 0;
    vi.stubGlobal("fetch", vi.fn(async () => {
      gets += 1;
      return json(403, { error: { code: "CSRF_TOKEN_INVALID", message: "CSRF" } });
    }));
    await expect(api.listHosts()).rejects.toMatchObject({ status: 403 });
    expect(gets).toBe(1);
  });
});

describe("request timeout and abort", () => {
  it("times out a hanging request with a same-origin explanation", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", vi.fn((_url: string, init?: RequestInit) => new Promise((_resolve, reject) => {
      init?.signal?.addEventListener("abort", () => {
        const err = new Error("aborted");
        err.name = "AbortError";
        reject(err);
      });
    })));
    const pending = api.listHosts();
    const assertion = expect(pending).rejects.toMatchObject({ kind: "network", code: "REQUEST_TIMEOUT" });
    await vi.advanceTimersByTimeAsync(API_TIMEOUT_MS + 1);
    await assertion;
    await expect(pending).rejects.toThrow(/same origin/i);
  });

  it("honours a caller AbortSignal as REQUEST_ABORTED", async () => {
    vi.stubGlobal("fetch", vi.fn((_url: string, init?: RequestInit) => new Promise((_resolve, reject) => {
      init?.signal?.addEventListener("abort", () => {
        const err = new Error("aborted");
        err.name = "AbortError";
        reject(err);
      });
    })));
    const controller = new AbortController();
    const pending = api.listHosts({ signal: controller.signal });
    controller.abort();
    await expect(pending).rejects.toMatchObject({ code: "REQUEST_ABORTED" });
  });

  it("network failures explain the same-origin contract", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    const err = await api.listHosts().catch((e) => e);
    expect(err).toBeInstanceOf(ApiFailure);
    expect(err.message).toMatch(/cannot reach/i);
    expect(err.message).toMatch(/same origin/i);
  });
});
