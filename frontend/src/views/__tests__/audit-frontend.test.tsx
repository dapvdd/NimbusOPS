import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SessionProvider, useSession } from "../../auth/Session";
import Login from "../Login";
import Applications from "../Applications";
import { Field } from "../../ui/Field";
import { AppShell } from "../../components/AppShell";

afterEach(() => {
  vi.unstubAllGlobals();
  sessionStorage.clear();
  localStorage.clear();
});

function json(body: unknown, status = 200) {
  return { ok: status >= 200 && status < 300, status, json: async () => body };
}

function LocationProbe() {
  const location = useLocation();
  return <div data-testid="location">{location.pathname}</div>;
}

describe("login return path", () => {
  it.each(["/\\evil.example", "//evil.example", "https://evil.example"])(
    "does not redirect a signed-in operator to %s",
    async (from) => {
      vi.stubGlobal("fetch", vi.fn(async (url: string) => {
        if (String(url).endsWith("/operators/me")) return json({ operator_id: "op-1", username: "admin", role: "ADMIN" });
        return json({ csrf_token: "t" });
      }));
      render(
        <MemoryRouter initialEntries={[{ pathname: "/login", state: { from } }]}>
          <SessionProvider>
            <LocationProbe />
            <Routes>
              <Route path="/login" element={<Login />} />
              <Route path="/" element={<p>Console home</p>} />
            </Routes>
          </SessionProvider>
        </MemoryRouter>,
      );
      await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent("/"));
      expect(await screen.findByText("Console home")).toBeInTheDocument();
    },
  );

  it("shows a clear same-origin error when the API is unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (String(url).endsWith("/operators/me")) return json({ error: { message: "expired" } }, 401);
      throw new TypeError("Failed to fetch");
    }));
    render(
      <MemoryRouter initialEntries={["/login"]}>
        <SessionProvider>
          <Login />
        </SessionProvider>
      </MemoryRouter>,
    );
    fireEvent.change(await screen.findByLabelText("Username"), { target: { value: "admin" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "secret" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/same origin/i);
    expect(screen.getByLabelText("Password")).toHaveAttribute("aria-describedby", "login-error");
    expect(screen.getByLabelText("Password")).toHaveAttribute("aria-invalid", "true");
  });
});

describe("logout cleanup", () => {
  it("clears operational sessionStorage and user state after server-confirmed logout", async () => {
    sessionStorage.setItem("nimbusops.setup.job.v1", "job-1");
    sessionStorage.setItem("nimbusops:admission:v1:[\"op-1\",\"deploy:x\"]", "operation-1");
    sessionStorage.setItem("unrelated", "keep");
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (String(url).endsWith("/operators/me")) return json({ operator_id: "op-1", username: "admin", role: "ADMIN" });
      return json({ csrf_token: "t", ok: true });
    }));
    function Harness() {
      const session = useSession();
      return (
        <div>
          <span>{session?.user ? session.user.username : "signed-out"}</span>
          <button onClick={() => void session?.logout()}>Log out</button>
        </div>
      );
    }
    render(
      <MemoryRouter>
        <SessionProvider>
          <Harness />
        </SessionProvider>
      </MemoryRouter>,
    );
    expect(await screen.findByText("admin")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Log out" }));
    expect(await screen.findByText("signed-out")).toBeInTheDocument();
    expect(sessionStorage.getItem("nimbusops.setup.job.v1")).toBeNull();
    expect(sessionStorage.getItem("nimbusops:admission:v1:[\"op-1\",\"deploy:x\"]")).toBeNull();
    expect(sessionStorage.getItem("unrelated")).toBe("keep");
  });
});

describe("Applications access URL safety", () => {
  function setupApps(appUrl: string, probeUrl: string) {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      const path = String(url);
      if (path.includes("/templates")) return json({ templates: [], count: 0 });
      if (path.endsWith("/hosts")) return json({ hosts: [{ id: "h-1", hostname: "host-1", status: "ONLINE" }], count: 1 });
      return json({
        applications: [{
          deployment_id: "d-1", host_id: "h-1", hostname: "host-1", template_key: "nginx-demo",
          container_name: "demo", container_state: "RUNNING", app_url: appUrl, probe_url: probeUrl,
          last_operation: null, http_ok: true, reported_at: new Date().toISOString(),
        }],
        count: 1,
      });
    }));
    render(
      <MemoryRouter>
        <Applications selectedHostId="h-1" />
      </MemoryRouter>,
    );
  }

  it("renders the API access URL as-is with noopener, distinct from probe URL", async () => {
    setupApps("https://apps.example.test:8443/", "http://10.0.0.5:18080/");
    const access = await screen.findByRole("link", { name: "https://apps.example.test:8443/" });
    expect(access).toHaveAttribute("href", "https://apps.example.test:8443/");
    expect(access).toHaveAttribute("rel", "noopener noreferrer");
    expect(access).toHaveAttribute("target", "_blank");
    expect(screen.getByText(/Access URL:/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "http://10.0.0.5:18080/" })).toBeInTheDocument();
  });

  it("never links a javascript: app_url from the agent", async () => {
    setupApps("javascript:alert(1)", "javascript:alert(2)");
    const row = await screen.findByTestId("app-row");
    expect(row).toHaveTextContent(/blocked: unsupported URL scheme/i);
    expect(screen.queryByRole("link", { name: /javascript:/i })).not.toBeInTheDocument();
    expect(row.querySelector('a[href^="javascript:"]')).toBeNull();
  });
});

describe("Field and skip link accessibility", () => {
  it("wires hint and error to the control with aria-describedby/aria-invalid", () => {
    render(
      <Field id="hostname" label="Hostname" hint="Must match the system hostname" error="Hostname already registered">
        <input id="hostname" />
      </Field>,
    );
    const input = screen.getByLabelText("Hostname");
    expect(input).toHaveAttribute("aria-describedby", "hostname-error hostname-hint");
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("alert")).toHaveTextContent("Hostname already registered");
  });

  it("AppShell offers a skip link to the main landmark", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json({
      status: "ok", version: "1.0.0-rc.2", build: "abc123", server_time: new Date().toISOString(), database: "ok",
    })));
    render(
      <MemoryRouter>
        <AppShell>
          <p>Console content</p>
        </AppShell>
      </MemoryRouter>,
    );
    const skip = screen.getByRole("link", { name: "Skip to main content" });
    expect(skip).toHaveAttribute("href", "#main-content");
    expect(document.getElementById("main-content")).not.toBeNull();
    expect(screen.getByText(/frontend v/)).toBeInTheDocument();
  });
});
