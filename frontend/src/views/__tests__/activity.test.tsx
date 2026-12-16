import { afterEach, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import Activity from "../Activity";

// Task 8: Activity reads the real operation history API (FR-08); the former
// applications-based mock is replaced by the operations contract.
afterEach(() => vi.unstubAllGlobals());

it("filters history to the selected real host", async () => {
  const fetchMock = vi.fn().mockImplementation((url: RequestInfo | URL) => {
    const target = String(url);
    if (target.includes("/operations")) {
      const hostFiltered = target.includes("host_id=a");
      return Promise.resolve({ ok: true, json: async () => ({
        operations: hostFiltered ? [
          { id: "op1", deployment_id: "1", host_id: "a", op_type: "DEPLOY", status: "SUCCEEDED", created_at: "2026-11-09T00:00:00Z", updated_at: "2026-11-09T00:00:00Z", completed_at: null, result: null, error_code: null, error_message: null },
        ] : [
          { id: "op1", deployment_id: "1", host_id: "a", op_type: "DEPLOY", status: "SUCCEEDED", created_at: "2026-11-09T00:00:00Z", updated_at: "2026-11-09T00:00:00Z", completed_at: null, result: null, error_code: null, error_message: null },
          { id: "op2", deployment_id: "2", host_id: "b", op_type: "STOP", status: "FAILED", created_at: "2026-11-09T00:00:00Z", updated_at: "2026-11-09T00:00:00Z", completed_at: null, result: null, error_code: null, error_message: null },
        ],
        count: hostFiltered ? 1 : 2,
      }) });
    }
    return Promise.resolve({ ok: true, json: async () => ({}) });
  });
  vi.stubGlobal("fetch", fetchMock);
  render(<Activity hostId="a" />);
  expect(await screen.findByText("op1")).toBeInTheDocument();
  // The view must have requested only host a's operations.
  expect(fetchMock.mock.calls.some(c => String(c[0]).includes("host_id=a"))).toBe(true);
  expect(screen.queryByText("op2")).not.toBeInTheDocument();
});

it("marks the newest operation and shows a count on each status pill", async () => {
  const totals: Record<string, number> = { ALL: 3, QUEUED: 0, RUNNING: 1, SUCCEEDED: 1, FAILED: 1, UNKNOWN: 0 };
  const fetchMock = vi.fn().mockImplementation((url: RequestInfo | URL) => {
    const target = String(url);
    const params = new URLSearchParams(target.split("?")[1] ?? "");
    const status = params.get("status") ?? "ALL";
    if (params.get("limit") === "1") {
      return Promise.resolve({ ok: true, json: async () => ({ operations: [], total: totals[status] ?? 0 }) });
    }
    return Promise.resolve({ ok: true, json: async () => ({
      operations: [
        { id: "d3654f2f", deployment_id: "d-1", host_id: "a", op_type: "DEPLOY", status: "SUCCEEDED", created_at: "2026-12-01T11:43:35Z", updated_at: "2026-12-01T11:43:35Z", completed_at: "2026-12-01T11:43:35Z", result: null, error_code: null, error_message: null },
        { id: "older-op", deployment_id: "d-1", host_id: "a", op_type: "START", status: "SUCCEEDED", created_at: "2026-11-29T05:18:23Z", updated_at: "2026-11-29T05:18:23Z", completed_at: null, result: null, error_code: null, error_message: null },
      ],
      total: 3,
    }) });
  });
  vi.stubGlobal("fetch", fetchMock);
  render(<Activity />);
  const latest = await screen.findByTestId("latest-operation");
  expect(latest).toHaveTextContent("d3654f2f");
  expect(latest).toHaveTextContent("Latest");
  expect(screen.queryByTestId("latest-operation")).not.toBeNull();
  const allPill = await screen.findByRole("button", { name: /ALL/ });
  expect(allPill).toHaveTextContent("(3)");
  expect(await screen.findByRole("button", { name: /SUCCEEDED/ })).toHaveTextContent("(1)");
  expect(await screen.findByRole("button", { name: /FAILED/ })).toHaveTextContent("(1)");
});

it("labels a SUCCEEDED-but-degraded operation instead of a clean success", async () => {
  const fetchMock = vi.fn().mockImplementation((url: RequestInfo | URL) => {
    const target = String(url);
    if (target.includes("/operations")) {
      return Promise.resolve({ ok: true, json: async () => ({
        operations: [
          { id: "op-deg", deployment_id: "1", host_id: "a", op_type: "DEPLOY", status: "SUCCEEDED", created_at: "2026-11-09T00:00:00Z", updated_at: "2026-11-09T00:00:00Z", completed_at: null, result: { degraded: true }, degraded: true, error_code: null, error_message: null },
        ],
        total: 1,
      }) });
    }
    return Promise.resolve({ ok: true, json: async () => ({}) });
  });
  vi.stubGlobal("fetch", fetchMock);
  render(<Activity />);
  expect(await screen.findByText(/Degraded — HTTP probe never returned 200/i)).toBeInTheDocument();
});
