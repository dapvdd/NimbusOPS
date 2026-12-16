import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import HostDocker from "../../components/HostDocker";
import type { Host } from "../../api/types";

let admin = false;
vi.mock("../../auth/Session", () => ({ useAdmin: () => admin }));

afterEach(() => vi.unstubAllGlobals());

const host = {
  id: "vm-2", hostname: "nimbus-syahrul", status: "ONLINE", docker_enabled: true, is_revoked: false,
} as Host;

function setup(inventory: Record<string, unknown>) {
  vi.stubGlobal("fetch", vi.fn(async () => ({
    ok: true,
    status: 200,
    json: async () => ({
      host_id: "vm-2",
      observed_at: "2026-11-16T10:00:00Z",
      received_at: "2026-11-16T10:00:01Z",
      age_seconds: 25,
      containers: [
        { id: "c-1", names: "managed-nginx", image: "nginx:1.27", state: "running", managed: true, deployment_id: "d-1" },
        { id: "c-2", names: "owner-secret-db", image: "postgres:16", state: "running", managed: false, deployment_id: null },
      ],
      ...inventory,
    }),
  })));
  render(
    <MemoryRouter>
      <HostDocker host={host} onChanged={() => {}} />
    </MemoryRouter>,
  );
}

describe("HostDocker inventory presentation", () => {
  it("VIEWER does not see unmanaged containers even if the API sends them", async () => {
    admin = false;
    setup({});
    expect(await screen.findByText("managed-nginx")).toBeInTheDocument();
    expect(screen.queryByText("owner-secret-db")).not.toBeInTheDocument();
    expect(screen.getByText(/hidden for VIEWER/i)).toBeInTheDocument();
  });

  it("ADMIN sees the full snapshot including unmanaged containers", async () => {
    admin = true;
    setup({});
    expect(await screen.findByText("owner-secret-db")).toBeInTheDocument();
    expect(screen.getByText("Unmanaged")).toBeInTheDocument();
  });

  it("labels incomplete/managed-only snapshots when the API reports them", async () => {
    admin = true;
    setup({ incomplete: true, managed_only: true, total_containers: 7 });
    expect(await screen.findByText(/Inventory incomplete/i)).toHaveTextContent(/2 of 7/);
    expect(screen.getByText(/Managed-only inventory/i)).toBeInTheDocument();
  });

  it("does not claim incompleteness when the API omits the fields", async () => {
    admin = true;
    setup({});
    expect(await screen.findByText("managed-nginx")).toBeInTheDocument();
    expect(screen.queryByText(/Inventory incomplete/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Managed-only inventory/i)).not.toBeInTheDocument();
  });
});
