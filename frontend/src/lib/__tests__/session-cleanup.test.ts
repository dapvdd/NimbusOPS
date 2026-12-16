import { afterEach, describe, expect, it, vi } from "vitest";
import { clearOperationalSessionState } from "../sessionCleanup";

afterEach(() => {
  sessionStorage.clear();
  localStorage.clear();
});

describe("clearOperationalSessionState", () => {
  it("removes operational keys from session and local storage, keeps unrelated keys", () => {
    sessionStorage.setItem("nimbusops:admission:v1:[\"op-1\",\"deploy:x\"]", "operation-1");
    sessionStorage.setItem("nimbusops.setup.job.v1", "job-1");
    sessionStorage.setItem("nimbusops.setup.confirm.v1", "{\"key\":\"k\"}");
    sessionStorage.setItem("unrelated", "keep");
    localStorage.setItem("nimbusops.setup.job.v1", "stale");
    localStorage.setItem("unrelated-local", "keep");

    clearOperationalSessionState();

    expect(sessionStorage.getItem("nimbusops:admission:v1:[\"op-1\",\"deploy:x\"]")).toBeNull();
    expect(sessionStorage.getItem("nimbusops.setup.job.v1")).toBeNull();
    expect(sessionStorage.getItem("nimbusops.setup.confirm.v1")).toBeNull();
    expect(sessionStorage.getItem("unrelated")).toBe("keep");
    expect(localStorage.getItem("nimbusops.setup.job.v1")).toBeNull();
    expect(localStorage.getItem("unrelated-local")).toBe("keep");
  });

  it("notifies in-memory mirrors via nimbusops:session-cleared", () => {
    const listener = vi.fn();
    window.addEventListener("nimbusops:session-cleared", listener);
    clearOperationalSessionState();
    window.removeEventListener("nimbusops:session-cleared", listener);
    expect(listener).toHaveBeenCalledTimes(1);
  });
});
