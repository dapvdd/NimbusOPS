import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import Applications from "../Applications";

const authState = vi.hoisted(() => ({ admin: true, operatorId: "operator-1" }));
vi.mock("../../auth/Session", () => ({
  useAdmin: () => authState.admin,
  useSession: () => ({ user: { operator_id: authState.operatorId, role: authState.admin ? "ADMIN" : "VIEWER" } }),
}));

let operatorSequence = 0;
beforeEach(() => {
  authState.admin = true;
  authState.operatorId = `operator-${++operatorSequence}`;
  sessionStorage.clear();
  vi.spyOn(window, "setInterval").mockReturnValue(1 as unknown as number);
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

function setup(state = "EXITED") {
  const requests: { url: string; method: string }[] = [];
  let lookupFails = true;
  let status = "RUNNING";
  vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    requests.push({ url, method });
    let body: unknown;
    if (url.includes("/operations/")) {
      if (lookupFails) return { ok: false, status: 503, json: async () => ({ error: { code: "UNAVAILABLE", message: "Operation lookup unavailable" } }) };
      body = { id: "admitted-operation-123", deployment_id: "d-1", host_id: "h-1", op_type: "DEPLOY", status, result: null };
    } else if (method === "POST") body = { operation_id: "admitted-operation-123", deployment_id: "d-1", host_id: "h-1", status: "QUEUED" };
    else if (url.endsWith("/templates")) body = { templates: [{ key: "nginx-demo", name: "Nginx", image: "nginx" }] };
    else if (url.endsWith("/hosts")) body = { hosts: [{ id: "h-1", hostname: "test-host", status: "ONLINE" }] };
    else body = { applications: [{ deployment_id: "d-1", host_id: "h-1", hostname: "test-host", template_key: "nginx-demo", container_name: "demo", container_state: state, app_url: "http://example.test", probe_url: "http://example.test", last_operation: null }], count: 1 };
    return { ok: true, status: 200, json: async () => body };
  }));
  const view = render(<Applications selectedHostId="h-1" />);
  return { requests, view, lookup: (fails: boolean, nextStatus = "RUNNING") => { lookupFails = fails; status = nextStatus; } };
}

it.each(["Deploy", "Start", "Stop"])("retains %s admission after lookup failure and rechecks without repeating the write", async (action) => {
  const { requests, lookup } = setup(action === "Stop" ? "RUNNING" : "EXITED");
  const button = await screen.findByRole("button", { name: action });
  fireEvent.click(button);
  expect(await screen.findByText("admitted-operation-123")).toBeInTheDocument();
  expect(await screen.findByRole("alert")).toHaveTextContent(/lookup unavailable/i);
  expect(screen.getByText(/result.*unverified/i)).toBeInTheDocument();
  // Re-query: the disabled reason swaps the button into a new DOM node (U6).
  expect(screen.getByRole("button", { name: new RegExp(`^${action}$`, "i") })).toBeDisabled();
  const scope = action === "Deploy" ? screen.getByText("Deploy new application").closest("section")! : screen.getByTestId("app-row");
  lookup(false, "SUCCEEDED");
  fireEvent.click(within(scope).getByRole("button", { name: /recheck operation/i }));
  await waitFor(() => expect(within(scope).queryByRole("alert")).not.toBeInTheDocument());
  expect(await within(scope).findByText(/succeeded/i)).toBeInTheDocument();
  expect(requests.filter(r => r.method === "POST")).toHaveLength(1);
  expect(requests.some(r => r.url.endsWith("/operations/admitted-operation-123") && r.method === "GET")).toBe(true);
});

it("makes polling failures visible and recoverable without resubmitting deployment", async () => {
  const { requests, lookup } = setup();
  lookup(false);
  fireEvent.click(await screen.findByRole("button", { name: "Deploy" }));
  expect(await screen.findByTestId("op-progress")).toHaveTextContent(/running/i);
  lookup(true);
  expect(await screen.findByRole("alert", {}, { timeout: 3_500 })).toHaveTextContent(/lookup unavailable/i);
  expect(screen.getByRole("button", { name: "Deploy" })).toBeDisabled();
  lookup(false, "SUCCEEDED");
  fireEvent.click(screen.getByRole("button", { name: /recheck operation/i }));
  expect(await screen.findByTestId("op-success")).toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(requests.filter(r => r.method === "POST")).toHaveLength(1);
});

it.each(["Deploy", "Start", "Stop"])("keeps %s writes blocked for UNKNOWN results while allowing read-only recheck", async action => {
  const { requests, lookup } = setup(action === "Stop" ? "RUNNING" : "EXITED");
  lookup(false, "UNKNOWN");
  fireEvent.click(await screen.findByRole("button", { name: action }));
  expect(await screen.findByText(/result is unverified/i)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: action })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: action }));
  fireEvent.click(screen.getByRole("button", { name: /recheck operation/i }));
  await waitFor(() => expect(requests.filter(r => r.url.includes("/operations/"))).toHaveLength(2));
  expect(requests.filter(r => r.method === "POST")).toHaveLength(1);
});

it.each(["Deploy", "Start", "Stop"])("recovers %s admission across unmount/remount without repeating an uncertain write", async action => {
  const { requests, view, lookup } = setup(action === "Stop" ? "RUNNING" : "EXITED");
  fireEvent.click(await screen.findByRole("button", { name: action }));
  await screen.findByRole("alert");
  view.unmount();
  render(<Applications selectedHostId="h-1" />);
  expect(await screen.findByText("admitted-operation-123")).toBeInTheDocument();
  const button = await screen.findByRole("button", { name: action });
  expect(button).toBeDisabled();
  fireEvent.click(button);
  await screen.findByRole("alert");
  lookup(false, "SUCCEEDED");
  fireEvent.click(screen.getByRole("button", { name: /recheck operation/i }));
  await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
  expect(requests.filter(r => r.method === "POST")).toHaveLength(1);
});

it("does not reveal another operator's admitted operation after remount", async () => {
  const { view } = setup();
  fireEvent.click(await screen.findByRole("button", { name: "Deploy" }));
  await screen.findByRole("alert");
  view.unmount();
  authState.operatorId = "different-operator";
  render(<Applications selectedHostId="h-1" />);
  expect(await screen.findByRole("button", { name: "Deploy" })).toBeEnabled();
  expect(screen.queryByText("admitted-operation-123")).not.toBeInTheDocument();
});

it("keeps deployment admission scoped to its host and stores only identifiers", async () => {
  const { view } = setup();
  fireEvent.click(await screen.findByRole("button", { name: "Deploy" }));
  await screen.findByRole("alert");
  expect(sessionStorage.length).toBe(1);
  const key = sessionStorage.key(0)!;
  expect(key).toContain(authState.operatorId);
  expect(key).toContain("deploy:h-1:nginx-demo");
  expect(sessionStorage.getItem(key)).toBe("admitted-operation-123");
  view.unmount();
  render(<Applications selectedHostId="h-2" />);
  expect(await screen.findByRole("button", { name: "Deploy" })).toBeEnabled();
  expect(screen.queryByText("admitted-operation-123")).not.toBeInTheDocument();
});

it("warns when tab persistence fails while retaining the ID and blocking repeats", async () => {
  const { requests } = setup();
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("Storage blocked"); });
  fireEvent.click(await screen.findByRole("button", { name: "Deploy" }));
  expect(await screen.findByText(/cannot be saved in this tab/i)).toBeInTheDocument();
  expect(screen.getByText("admitted-operation-123")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Deploy" })).toBeDisabled();
  expect(requests.filter(r => r.method === "POST")).toHaveLength(1);
});

it.each(["Start", "Stop"])("blocks %s for server UNKNOWN without local admission", async action => {
  setup(action === "Stop" ? "RUNNING" : "EXITED");
  const original = globalThis.fetch;
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const response = await original(input, init);
    if (String(input).endsWith("/applications")) {
      const body = await response.json();
      body.applications[0].last_operation = { id: "server-unknown", status: "UNKNOWN", op_type: "DEPLOY" };
      return jsonResponse(body);
    }
    return response;
  }));
  fireEvent.click(await screen.findByRole("button", { name: /refresh state/i }));
  await screen.findByText("Unknown result");
  expect(screen.getByRole("button", { name: action })).toBeDisabled();
});

it("blocks lifecycle writes for an applicable UNKNOWN deploy admission", async () => {
  const { lookup, requests } = setup();
  lookup(false, "UNKNOWN");
  fireEvent.click(await screen.findByRole("button", { name: "Deploy" }));
  await screen.findByTestId("op-unknown");
  const start = screen.getByRole("button", { name: "Start" });
  expect(start).toBeDisabled();
  fireEvent.click(start);
  expect(requests.filter(r => r.method === "POST")).toHaveLength(1);
});

it.each(["Deploy", "Start", "Stop"])("reconciles deferred %s admission after remount and blocks a second POST", async action => {
  const { requests, view } = setup(action === "Stop" ? "RUNNING" : "EXITED");
  const original = globalThis.fetch;
  let resolvePost!: (value: Awaited<ReturnType<typeof fetch>>) => void;
  vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "POST") {
      requests.push({ url: String(input), method: "POST" });
      return new Promise(resolve => { resolvePost = resolve; });
    }
    return original(input, init);
  }));
  fireEvent.click(await screen.findByRole("button", { name: action }));
  view.unmount();
  render(<Applications selectedHostId="h-1" />);
  const replacement = await screen.findByRole("button", { name: action });
  expect(replacement).toBeDisabled();
  fireEvent.click(replacement);
  await act(async () => { resolvePost(jsonResponse({ operation_id: "late-admission" }) as Response); });
  expect(await screen.findByText("late-admission")).toBeInTheDocument();
  expect(requests.filter(r => r.method === "POST")).toHaveLength(1);
});

it("hides and stops polling lifecycle admissions as VIEWER and recovers on ADMIN return", async () => {
  const { requests, view } = setup();
  fireEvent.click(await screen.findByRole("button", { name: "Start" }));
  await screen.findByRole("alert");
  authState.admin = false;
  view.rerender(<Applications selectedHostId="h-1" />);
  expect(screen.queryByText("admitted-operation-123")).not.toBeInTheDocument();
  const reads = requests.filter(r => r.url.includes("/operations/")).length;
  await act(async () => { await new Promise(resolve => window.setTimeout(resolve, 2100)); });
  expect(requests.filter(r => r.url.includes("/operations/"))).toHaveLength(reads);
  authState.admin = true;
  view.rerender(<Applications selectedHostId="h-1" />);
  expect(await screen.findByText("admitted-operation-123")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
});

it("fails closed with a recovery warning when admission storage cannot be read", async () => {
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("Storage blocked"); });
  setup();
  expect(await within((await screen.findByText("Deploy new application")).closest("section")!).findByText(/cannot read.*admission/i)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Deploy" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
});

// Original HEAD regression coverage, retained alongside admission regressions.
function jsonResponse(body: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  };
}

const templates = {
  templates: [
    {
      key: "nginx-demo",
      name: "Nginx Web Server",
      description: "Deterministic single-container Nginx.",
      image: "nginx:1.27-alpine",
      container_port: 80,
      host_port: 18080,
      is_approved: true,
    },
  ],
};

const productionTemplates = {
  templates: [
    { key: "apache-httpd", name: "Apache HTTP Server", description: "Apache HTTP server.", image: "httpd@sha256:5ddc13143f251758eb7277bdb5ec5afee3a67c5a226861ec4f12b6bcf5e62b8f", container_port: 80, host_port: 18083, is_approved: true },
    { key: "caddy-web", name: "Caddy Web Server", description: "Caddy web server.", image: "caddy@sha256:fc9cbc100585871d18d4e451cca7021785c90a7006087427ae5ceb3e4efe6424", container_port: 80, host_port: 18082, is_approved: true },
    { key: "http-echo", name: "HTTP Echo Service", description: "HTTP echo service.", image: "ealen/echo-server@sha256:491b3159ed7c1cfbc23b230398f5d866f19521c83f992ca124f939438c495aa9", container_port: 80, host_port: 18084, is_approved: true },
    { key: "nginx-demo", name: "Nginx Web Server", description: "Deterministic single-container Nginx.", image: "nginx:1.27-alpine", container_port: 80, host_port: 18080, is_approved: true },
    { key: "traefik-whoami", name: "Traefik Whoami", description: "HTTP echo service.", image: "traefik/whoami@sha256:80f8bb74f634d45d55967820a702c5fddf01cf92968bb29ed7a3573dd16b0e55", container_port: 80, host_port: 18081, is_approved: true },
  ],
};

const hosts = {
  hosts: [
    { id: "h-1", hostname: "web-01", status: "ONLINE" },
    { id: "h-2", hostname: "db-01", status: "OFFLINE" },
  ],
  count: 2,
};

const noApps = { applications: [], count: 0 };

const runningApp = {
  deployment_id: "dep-1",
  host_id: "h-1",
  hostname: "web-01",
  template_key: "nginx-demo",
  container_name: "nimbusops-nginx-demo-abc12345",
  app_url: "http://localhost:18080/",
  probe_url: "http://localhost:18080/",
  last_operation: {
    id: "op-1",
    deployment_id: "dep-1",
    host_id: "h-1",
    op_type: "DEPLOY",
    status: "SUCCEEDED",
    created_at: "2026-11-08T10:00:00Z",
    updated_at: "2026-11-08T10:01:00Z",
    completed_at: "2026-11-08T10:01:00Z",
    result: { container_state: "RUNNING", http_ok: true, app_url: "http://localhost:18080/" },
    error_code: null,
    error_message: null,
  },
  container_state: "RUNNING",
  http_ok: true,
  reported_at: "2026-11-08T10:01:00Z",
};

const stoppedApp = {
  ...runningApp,
  deployment_id: "dep-2",
  container_name: "nimbusops-nginx-demo-def67890",
  container_state: "EXITED",
  http_ok: null,
  last_operation: {
    ...runningApp.last_operation,
    id: "op-2",
    status: "SUCCEEDED",
    result: { container_state: "EXITED", http_ok: null },
  },
};

function renderView() {
  return render(
    <MemoryRouter>
      <Applications />
    </MemoryRouter>,
  );
}

describe("Applications — rendering", () => {
  it.each([true, false, null])("separates operation, container and last probe (%s)", async httpOk => {
    vi.stubGlobal("fetch", vi.fn((url: string) => {
      if (url.includes("/templates")) return Promise.resolve(jsonResponse(templates));
      if (url.includes("/hosts")) return Promise.resolve(jsonResponse(hosts));
      return Promise.resolve(jsonResponse({ applications: [{ ...runningApp, http_ok: httpOk }], count: 1 }));
    }));
    renderView();
    const row = await screen.findByTestId("app-row");
    expect(row).toHaveTextContent("Deploy succeeded");
    expect(row).toHaveTextContent("Container: Running");
    expect(row).toHaveTextContent(httpOk === null ? "Last HTTP probe: No result" : `Last HTTP probe: ${httpOk ? "Passed" : "Failed"}`);
    if (httpOk !== null) expect(row).toHaveTextContent("2026-11-08 10:01:00 UTC (17:01:00 WIB)");
    expect(row).not.toHaveTextContent("probe time unavailable");
    expect(row).not.toHaveTextContent("HTTP check failing");
    expect(row).not.toHaveTextContent("application responding");
  });

  it("marks a probe UNVERIFIED when no probe time was recorded", async () => {
    vi.stubGlobal("fetch", vi.fn((url: string) => {
      if (url.includes("/templates")) return Promise.resolve(jsonResponse(templates));
      if (url.includes("/hosts")) return Promise.resolve(jsonResponse(hosts));
      return Promise.resolve(jsonResponse({ applications: [{ ...runningApp, reported_at: null }], count: 1 }));
    }));
    renderView();
    const row = await screen.findByTestId("app-row");
    expect(row).toHaveTextContent("Last HTTP probe: UNVERIFIED (no probe time recorded)");
    expect(row).not.toHaveTextContent("Last HTTP probe: Passed");
  });

  it("shows a distinct probe URL per deployment, never one shared host URL", async () => {
    const whoamiApp = {
      ...runningApp,
      deployment_id: "dep-2",
      template_key: "traefik-whoami",
      container_name: "nimbusops-traefik-whoami-abc12345",
      app_url: "http://localhost:18081/",
      probe_url: "http://localhost:18081/",
    };
    vi.stubGlobal("fetch", vi.fn((url: string) => {
      if (url.includes("/templates")) return Promise.resolve(jsonResponse(templates));
      if (url.includes("/hosts")) return Promise.resolve(jsonResponse(hosts));
      return Promise.resolve(jsonResponse({ applications: [runningApp, whoamiApp], count: 2 }));
    }));
    renderView();
    const rows = await screen.findAllByTestId("app-row");
    expect(rows).toHaveLength(2);
    const nginxLink = within(rows[0]).getByRole("link", { name: "http://localhost:18080/" });
    const whoamiLink = within(rows[1]).getByRole("link", { name: "http://localhost:18081/" });
    expect(nginxLink).toHaveAttribute("href", "http://localhost:18080/");
    expect(whoamiLink).toHaveAttribute("href", "http://localhost:18081/");
    expect(nginxLink.getAttribute("href")).not.toBe(whoamiLink.getAttribute("href"));
  });

  it("explains an unverified deployment admission with a read-only remedy", async () => {
    const { requests, lookup } = setup("EXITED");
    fireEvent.click(await screen.findByRole("button", { name: "Deploy" }));
    expect(await screen.findByText("admitted-operation-123")).toBeInTheDocument();
    const row = screen.getByTestId("app-row");
    expect(within(row).getByText(/Deployment admission is unverified/)).toBeInTheDocument();
    expect(within(row).getByText(/Missing check:/)).toBeInTheDocument();
    expect(within(row).getByText(/Only the ADMIN operator/)).toBeInTheDocument();
    expect(within(row).getByText(/Next step: recheck the operation/)).toBeInTheDocument();
    const activityLink = within(row).getByRole("link", { name: /view in activity/i });
    expect(activityLink).toHaveAttribute("href", "/activity");
    const start = within(row).getByRole("button", { name: "Start" });
    expect(start).toBeDisabled();
    expect(start).toHaveAttribute("title", expect.stringMatching(/deployment admission is unverified/i));
    const recheck = within(row).getByRole("button", { name: /recheck deployment operation/i });
    expect(recheck).toBeEnabled();
    lookup(false, "SUCCEEDED");
    fireEvent.click(recheck);
    await waitFor(() => expect(screen.queryByText(/Deployment admission is unverified/)).not.toBeInTheDocument());
    expect(requests.filter(r => r.method === "POST")).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Start" })).toBeEnabled();
  });

  it("shows the exact HTTP status when the agent reports one", async () => {
    vi.stubGlobal("fetch", vi.fn((url: string) => {
      if (url.includes("/templates")) return Promise.resolve(jsonResponse(templates));
      if (url.includes("/hosts")) return Promise.resolve(jsonResponse(hosts));
      return Promise.resolve(jsonResponse({ applications: [{ ...runningApp, http_status: 200 }], count: 1 }));
    }));
    renderView();
    const row = await screen.findByTestId("app-row");
    expect(row).toHaveTextContent("HTTP status: 200");
  });

  it.each(["FAILED", "QUEUED"])("does not hide reported state/probe behind %s operation", async status => {
    vi.stubGlobal("fetch", vi.fn((url: string) => {
      if (url.includes("/templates")) return Promise.resolve(jsonResponse(templates));
      if (url.includes("/hosts")) return Promise.resolve(jsonResponse(hosts));
      return Promise.resolve(jsonResponse({ applications: [{ ...runningApp, last_operation: { ...runningApp.last_operation, status } }], count: 1 }));
    }));
    renderView();
    const row = await screen.findByTestId("app-row");
    expect(row).toHaveTextContent("Container: Running");
    expect(row).toHaveTextContent("Last HTTP probe: Passed");
  });

  it("renders loading state first", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    renderView();
    expect(screen.getByTestId("loading-panel")).toBeInTheDocument();
  });

  it("renders templates, host selector, and empty app list", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url.includes("/templates")) return Promise.resolve(jsonResponse(templates));
        if (url.includes("/applications")) return Promise.resolve(jsonResponse(noApps));
        if (url.includes("/hosts")) return Promise.resolve(jsonResponse(hosts));
        return Promise.resolve(jsonResponse({}, 404));
      }),
    );
    renderView();
    await waitFor(() => expect(screen.getByText(/deploy new application/i)).toBeInTheDocument());
    expect(screen.getByRole("combobox", { name: /template/i })).toBeInTheDocument();
    expect(screen.getByTestId("empty-panel")).toBeInTheDocument();
  });

  it("offers five production template labels without Demo", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url.includes("/templates")) return Promise.resolve(jsonResponse(productionTemplates));
        if (url.includes("/applications")) return Promise.resolve(jsonResponse(noApps));
        if (url.includes("/hosts")) return Promise.resolve(jsonResponse(hosts));
        return Promise.resolve(jsonResponse({}, 404));
      }),
    );
    renderView();
    const selector = await screen.findByLabelText(/^Template$/i);
    await waitFor(() => expect(selector).toBeEnabled());
    const options = within(selector).getAllByRole("option").map((option) => (option.textContent ?? "").split(" (")[0]);
    expect(options).toEqual([
      "Apache HTTP Server",
      "Caddy Web Server",
      "HTTP Echo Service",
      "Nginx Web Server",
      "Traefik Whoami",
    ]);
    expect(options.some((label) => /demo/i.test(label ?? ""))).toBe(false);
  });

  it("renders error state when API unreachable", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("network down");
      }),
    );
    renderView();
    await waitFor(() => expect(screen.getByTestId("error-panel")).toBeInTheDocument());
  });
});

describe("Applications — deploy interaction", () => {
  it("does not invent container running when successful result has no state", async () => {
    vi.stubGlobal("fetch", vi.fn((url: string) => {
      if (url.includes("/applications/deploy")) return Promise.resolve(jsonResponse({ operation_id: "op-no-state" }));
      if (url.includes("/operations/op-no-state")) return Promise.resolve(jsonResponse({ id: "op-no-state", op_type: "DEPLOY", status: "SUCCEEDED", result: null }));
      if (url.includes("/templates")) return Promise.resolve(jsonResponse(templates));
      if (url.includes("/applications")) return Promise.resolve(jsonResponse({ applications: [], count: 0 }));
      if (url.includes("/hosts")) return Promise.resolve(jsonResponse(hosts));
      return Promise.resolve(jsonResponse({}, 404));
    }));
    renderView();
    fireEvent.click(await screen.findByRole("button", { name: /^deploy$/i }));
    const result = await screen.findByTestId("op-success");
    expect(result).toHaveTextContent("Succeeded");
    expect(result).not.toHaveTextContent("container running");
  });
  it("deploy click POSTs and shows queued/running progress then success", async () => {
    const deployBody = {
      operation_id: "op-new",
      deployment_id: "dep-1",
      host_id: "h-1",
      template_key: "nginx-demo",
      status: "QUEUED",
      container_name: "nimbusops-nginx-demo-abc12345",
      app_url: "http://localhost:18080/",
      deduplicated: false,
    };
    const opQueued = {
      id: "op-new",
      deployment_id: "dep-1",
      host_id: "h-1",
      op_type: "DEPLOY",
      status: "QUEUED",
      created_at: "2026-11-08T10:00:00Z",
      updated_at: "2026-11-08T10:00:00Z",
      completed_at: null,
      result: null,
      error_code: null,
      error_message: null,
    };
    const opDone = { ...opQueued, status: "SUCCEEDED", result: { http_ok: true } };
    let opPolls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) => {
        if (url.includes("/applications/deploy") && init?.method === "POST") {
          return Promise.resolve(jsonResponse(deployBody));
        }
        if (url.includes("/operations/op-new")) {
          opPolls += 1;
          return Promise.resolve(jsonResponse(opPolls === 1 ? opQueued : opDone));
        }
        if (url.includes("/templates")) return Promise.resolve(jsonResponse(templates));
        if (url.includes("/applications") && !init?.method) {
          return Promise.resolve(jsonResponse({ applications: [runningApp], count: 1 }));
        }
        if (url.includes("/hosts")) return Promise.resolve(jsonResponse(hosts));
        return Promise.resolve(jsonResponse({}, 404));
      }),
    );
    renderView();
    const deployBtn = await screen.findByRole("button", { name: /deploy/i });
    fireEvent.click(deployBtn);
    await waitFor(() => expect(screen.getByTestId("operation-panel")).toBeInTheDocument());
    // Queued feedback first.
    await waitFor(() => expect(screen.getByTestId("op-progress")).toBeInTheDocument());
    // Terminal feedback after the poll flip.
    await waitFor(() => expect(screen.getByTestId("op-success")).toBeInTheDocument(), { timeout: 3000 });
  });

  it("deploy sends selected template key", async () => {
    const twoTemplates = {
      templates: [
        ...templates.templates,
        {
          key: "traefik-whoami",
          name: "Traefik Whoami",
          description: "Lightweight HTTP echo service.",
          image: "traefik/whoami@sha256:80f8bb74f634d45d55967820a702c5fddf01cf92968bb29ed7a3573dd16b0e55",
          container_port: 80,
          host_port: 18081,
          is_approved: true,
        },
      ],
    };
    let deployBody: unknown;
    vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
      if (url.includes("/applications/deploy") && init?.method === "POST") {
        deployBody = JSON.parse(String(init.body));
        return Promise.resolve(jsonResponse({
          operation_id: "op-selected",
          deployment_id: "dep-selected",
          host_id: "h-1",
          template_key: "traefik-whoami",
          status: "QUEUED",
          container_name: "nimbusops-traefik-whoami-h-1",
          app_url: "http://localhost:18081/",
          deduplicated: false,
        }));
      }
      if (url.includes("/operations/op-selected")) {
        return Promise.resolve(jsonResponse({
          id: "op-selected",
          deployment_id: "dep-selected",
          host_id: "h-1",
          op_type: "DEPLOY",
          status: "SUCCEEDED",
          created_at: "2026-11-30T10:00:00Z",
          updated_at: "2026-11-30T10:00:01Z",
          completed_at: "2026-11-30T10:00:01Z",
          result: { http_ok: true },
          error_code: null,
          error_message: null,
        }));
      }
      if (url.includes("/templates")) return Promise.resolve(jsonResponse(twoTemplates));
      if (url.includes("/applications")) return Promise.resolve(jsonResponse(noApps));
      if (url.includes("/hosts")) return Promise.resolve(jsonResponse(hosts));
      return Promise.resolve(jsonResponse({}, 404));
    }));

    renderView();
    const selector = await screen.findByLabelText(/^Template$/i);
    expect(selector).toBeEnabled();
    fireEvent.change(selector, { target: { value: "traefik-whoami" } });
    fireEvent.click(await screen.findByRole("button", { name: /^deploy$/i }));

    await waitFor(() => expect(deployBody).toEqual({ host_id: "h-1", template_key: "traefik-whoami" }));
    expect(await screen.findByTestId("op-success")).toBeInTheDocument();
  });

  it("shows failure feedback with error code", async () => {
    const opFailed = {
      id: "op-new",
      deployment_id: "dep-1",
      host_id: "h-1",
      op_type: "DEPLOY",
      status: "FAILED",
      created_at: "2026-11-08T10:00:00Z",
      updated_at: "2026-11-08T10:00:00Z",
      completed_at: "2026-11-08T10:01:00Z",
      result: null,
      error_code: "PORT_CONFLICT",
      error_message: "host port 8080 unavailable",
    };
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) => {
        if (url.includes("/applications/deploy") && init?.method === "POST") {
          return Promise.resolve(
            jsonResponse({
              operation_id: "op-new",
              deployment_id: "dep-1",
              host_id: "h-1",
              template_key: "nginx-demo",
              status: "QUEUED",
              container_name: "nimbusops-nginx-demo-abc12345",
              app_url: "http://localhost:18080/",
              deduplicated: false,
            }),
          );
        }
        if (url.includes("/operations/op-new")) return Promise.resolve(jsonResponse(opFailed));
        if (url.includes("/templates")) return Promise.resolve(jsonResponse(templates));
        if (url.includes("/applications") && !init?.method) return Promise.resolve(jsonResponse(noApps));
        if (url.includes("/hosts")) return Promise.resolve(jsonResponse(hosts));
        return Promise.resolve(jsonResponse({}, 404));
      }),
    );
    renderView();
    const deployBtn = await screen.findByRole("button", { name: /deploy/i });
    fireEvent.click(deployBtn);
    await waitFor(() => expect(screen.getByTestId("op-failure")).toBeInTheDocument());
    expect(screen.getByText(/PORT_CONFLICT/)).toBeInTheDocument();
  });

  it("shows unknown-result feedback", async () => {
    const opUnknown = {
      id: "op-new",
      deployment_id: "dep-1",
      host_id: "h-1",
      op_type: "DEPLOY",
      status: "UNKNOWN",
      created_at: "2026-11-08T10:00:00Z",
      updated_at: "2026-11-08T10:00:00Z",
      completed_at: "2026-11-08T10:01:00Z",
      result: null,
      error_code: "TIMEOUT",
      error_message: "docker command timed out",
    };
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) => {
        if (url.includes("/applications/deploy") && init?.method === "POST") {
          return Promise.resolve(
            jsonResponse({
              operation_id: "op-new",
              deployment_id: "dep-1",
              host_id: "h-1",
              template_key: "nginx-demo",
              status: "QUEUED",
              container_name: "nimbusops-nginx-demo-abc12345",
              app_url: "http://localhost:18080/",
              deduplicated: false,
            }),
          );
        }
        if (url.includes("/operations/op-new")) return Promise.resolve(jsonResponse(opUnknown));
        if (url.includes("/templates")) return Promise.resolve(jsonResponse(templates));
        if (url.includes("/applications") && !init?.method) return Promise.resolve(jsonResponse(noApps));
        if (url.includes("/hosts")) return Promise.resolve(jsonResponse(hosts));
        return Promise.resolve(jsonResponse({}, 404));
      }),
    );
    renderView();
    const deployBtn = await screen.findByRole("button", { name: /deploy/i });
    fireEvent.click(deployBtn);
    await waitFor(() => expect(screen.getByTestId("op-unknown")).toBeInTheDocument());
  });
});

describe("Applications — lifecycle controls", () => {
  it("stop enabled when running, start disabled; stop click POSTs", async () => {
    const stopCalls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) => {
        if (url.includes("/applications/dep-1/stop") && init?.method === "POST") {
          stopCalls.push(url);
          return Promise.resolve(
            jsonResponse({
              operation_id: "op-stop",
              deployment_id: "dep-1",
              host_id: "h-1",
              template_key: "nginx-demo",
              status: "QUEUED",
              container_name: "nimbusops-nginx-demo-abc12345",
              app_url: "http://localhost:18080/",
              deduplicated: false,
            }),
          );
        }
        if (url.includes("/templates")) return Promise.resolve(jsonResponse(templates));
        if (url.includes("/applications") && !init?.method) {
          return Promise.resolve(jsonResponse({ applications: [runningApp], count: 1 }));
        }
        if (url.includes("/hosts")) return Promise.resolve(jsonResponse(hosts));
        return Promise.resolve(jsonResponse({}, 404));
      }),
    );
    renderView();
    const stopBtn = await screen.findByRole("button", { name: /^stop$/i });
    await waitFor(() => expect(stopBtn).not.toBeDisabled());
    const startBtn = screen.getByRole("button", { name: /^start$/i });
    expect(startBtn).toBeDisabled();
    fireEvent.click(stopBtn);
    await waitFor(() => expect(stopCalls.length).toBe(1));
  });

  it("start enabled when stopped, stop disabled when stopped", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) => {
        if (url.includes("/templates")) return Promise.resolve(jsonResponse(templates));
        if (url.includes("/applications") && !init?.method) {
          return Promise.resolve(jsonResponse({ applications: [stoppedApp], count: 1 }));
        }
        if (url.includes("/hosts")) return Promise.resolve(jsonResponse(hosts));
        return Promise.resolve(jsonResponse({}, 404));
      }),
    );
    renderView();
    const startBtn = await screen.findByRole("button", { name: /^start$/i });
    await waitFor(() => expect(startBtn).not.toBeDisabled());
    expect(screen.getByRole("button", { name: /^stop$/i })).toBeDisabled();
    expect(screen.getByText(/stopped/i)).toBeInTheDocument();
  });
});

describe("Applications — remove (undeploy)", () => {
  it("shows Remove button for ADMIN; confirm dialog names the container; typed name unlocks confirm", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) => {
        if (url.includes("/templates")) return Promise.resolve(jsonResponse(templates));
        if (url.includes("/applications") && !init?.method) {
          return Promise.resolve(jsonResponse({ applications: [runningApp], count: 1 }));
        }
        if (url.includes("/hosts")) return Promise.resolve(jsonResponse(hosts));
        return Promise.resolve(jsonResponse({}, 404));
      }),
    );
    renderView();
    const removeBtn = await screen.findByTestId("remove-button");
    expect(removeBtn).toBeInTheDocument();
    fireEvent.click(removeBtn);
    // Dialog appears, names the container, and confirm starts disabled.
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent(runningApp.container_name);
    const confirm = within(dialog).getByRole("button", { name: /remove application/i });
    expect(confirm).toBeDisabled();
    // Typing the exact container name enables confirm.
    fireEvent.change(within(dialog).getByLabelText(/type the container name/i), {
      target: { value: runningApp.container_name },
    });
    expect(confirm).toBeEnabled();
    fireEvent.click(within(dialog).getByRole("button", { name: /cancel/i }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("confirmed Remove POSTs to /remove, tracks the operation, and refreshes the list on SUCCEEDED", async () => {
    const removeCalls: string[] = [];
    let listCalls = 0;
    let removeStatus = "QUEUED";
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) => {
        if (url.includes("/applications/dep-1/remove") && init?.method === "POST") {
          removeCalls.push(url);
          return Promise.resolve(jsonResponse({
            operation_id: "op-remove",
            deployment_id: "dep-1",
            host_id: "h-1",
            template_key: "nginx-demo",
            status: "QUEUED",
            container_name: runningApp.container_name,
            app_url: "http://localhost:18080/",
            deduplicated: false,
            op_type: "REMOVE",
          }));
        }
        if (url.includes("/operations/op-remove")) {
          return Promise.resolve(jsonResponse({
            id: "op-remove",
            deployment_id: "dep-1",
            host_id: "h-1",
            op_type: "REMOVE",
            status: removeStatus,
            result: { already_absent: false },
          }));
        }
        if (url.includes("/templates")) return Promise.resolve(jsonResponse(templates));
        if (url.includes("/applications") && !init?.method) {
          listCalls += 1;
          // After the remove succeeds the app is gone from the fleet.
          return Promise.resolve(jsonResponse(
            removeStatus === "SUCCEEDED" ? noApps : { applications: [runningApp], count: 1 },
          ));
        }
        if (url.includes("/hosts")) return Promise.resolve(jsonResponse(hosts));
        return Promise.resolve(jsonResponse({}, 404));
      }),
    );
    renderView();
    fireEvent.click(await screen.findByTestId("remove-button"));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText(/type the container name/i), {
      target: { value: runningApp.container_name },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: /remove application/i }));
    await waitFor(() => expect(removeCalls.length).toBe(1));
    // Operation tracking shows the REMOVE op; then it succeeds and the list refreshes.
    expect(await screen.findByText("op-remove")).toBeInTheDocument();
    removeStatus = "SUCCEEDED";
    fireEvent.click(screen.getByRole("button", { name: /recheck operation/i }));
    await waitFor(() => expect(screen.queryByTestId("app-row")).not.toBeInTheDocument());
    expect(screen.getByTestId("empty-panel")).toBeInTheDocument();
  });

  it("VIEWER never sees a Remove control", async () => {
    authState.admin = false;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url.includes("/templates")) return Promise.resolve(jsonResponse(templates));
        if (url.includes("/applications")) return Promise.resolve(jsonResponse({ applications: [runningApp], count: 1 }));
        if (url.includes("/hosts")) return Promise.resolve(jsonResponse(hosts));
        return Promise.resolve(jsonResponse({}, 404));
      }),
    );
    renderView();
    await screen.findByText(runningApp.container_name);
    expect(screen.queryByTestId("remove-button")).not.toBeInTheDocument();
  });
});

describe("Applications — role and lifecycle status consumers", () => {
  it("VIEWER has no deploy, start, or stop control in the DOM", async () => {
    authState.admin = false;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url.includes("/templates")) return Promise.resolve(jsonResponse(templates));
        if (url.includes("/applications")) return Promise.resolve(jsonResponse({ applications: [runningApp], count: 1 }));
        if (url.includes("/hosts")) return Promise.resolve(jsonResponse(hosts));
        return Promise.resolve(jsonResponse({}, 404));
      }),
    );
    renderView();

    await screen.findByText(runningApp.container_name);
    expect(screen.queryByText(/deploy new application/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^deploy$/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^start$/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^stop$/i })).not.toBeInTheDocument();
    // Read-only affordances remain.
    expect(screen.getByRole("button", { name: /refresh state/i })).toBeInTheDocument();
  });

  it("a revoked host says re-enroll is required instead of promising a later run", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url.includes("/templates")) return Promise.resolve(jsonResponse(templates));
        if (url.includes("/applications")) return Promise.resolve(jsonResponse(noApps));
        if (url.includes("/hosts")) {
          return Promise.resolve(jsonResponse({ hosts: [{ id: "h-rev", hostname: "revoked-vm", status: "REVOKED" }], count: 1 }));
        }
        return Promise.resolve(jsonResponse({}, 404));
      }),
    );
    render(
      <MemoryRouter>
        <Applications selectedHostId="h-rev" />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/re-enroll required/i)).toBeInTheDocument();
    expect(screen.queryByText(/will run when the agent reconnects/i)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^deploy$/i })).toBeDisabled();
  });

  it("disables non-ONLINE hosts in the host dropdown with their status in the label (U5)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url.includes("/templates")) return Promise.resolve(jsonResponse(templates));
        if (url.includes("/applications")) return Promise.resolve(jsonResponse(noApps));
        if (url.includes("/hosts")) return Promise.resolve(jsonResponse(hosts));
        return Promise.resolve(jsonResponse({}, 404));
      }),
    );
    renderView();
    const selector = await screen.findByLabelText(/^Host$/i);
    await waitFor(() => expect(selector).toBeEnabled());
    const options = within(selector).getAllByRole("option");
    const online = options.find((o) => o.textContent?.includes("web-01"))!;
    const offline = options.find((o) => o.textContent?.includes("db-01"))!;
    expect(online).toBeEnabled();
    expect(offline).toBeDisabled();
    expect(offline).toHaveTextContent("OFFLINE");
    expect(online).toHaveTextContent("ONLINE");
  });

  it("shows the disabled reason as visible text next to Deploy, not only a tooltip (U6)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url.includes("/templates")) return Promise.resolve(jsonResponse(templates));
        if (url.includes("/applications")) return Promise.resolve(jsonResponse(noApps));
        if (url.includes("/hosts")) return Promise.resolve(jsonResponse({ hosts: [{ id: "h-rev", hostname: "revoked-vm", status: "REVOKED" }], count: 1 }));
        return Promise.resolve(jsonResponse({}, 404));
      }),
    );
    render(
      <MemoryRouter>
        <Applications selectedHostId="h-rev" />
      </MemoryRouter>,
    );
    const reason = await screen.findByRole("note");
    expect(reason).toHaveTextContent(/Credential revoked/);
    expect(screen.getByRole("button", { name: /^deploy$/i })).toBeDisabled();
  });

  it("shows a visible reason when Start is disabled because the app already runs (U6)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url.includes("/templates")) return Promise.resolve(jsonResponse(templates));
        if (url.includes("/applications")) return Promise.resolve(jsonResponse({ applications: [runningApp], count: 1 }));
        if (url.includes("/hosts")) return Promise.resolve(jsonResponse(hosts));
        return Promise.resolve(jsonResponse({}, 404));
      }),
    );
    renderView();
    const start = await screen.findByRole("button", { name: /^start$/i });
    await waitFor(() => expect(start).toBeDisabled());
    expect(screen.getByRole("note")).toHaveTextContent(/already running/i);
  });
});
