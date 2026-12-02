import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { ServerList } from "../ServerList";

afterEach(() => vi.unstubAllGlobals());

it("shows the status as text next to each host, not colour alone", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => ({
        hosts: [
          { id: "h-1", hostname: "web-01", status: "ONLINE" },
          { id: "h-2", hostname: "db-01", status: "OFFLINE" },
          { id: "h-3", hostname: "old-01", status: "REVOKED", is_revoked: true },
        ],
        count: 3,
      }),
    })),
  );
  render(
    <MemoryRouter>
      <ServerList />
    </MemoryRouter>,
  );
  await waitFor(() => expect(screen.getByText("web-01")).toBeInTheDocument());
  expect(screen.getByText("Online")).toBeInTheDocument();
  expect(screen.getByText("Offline")).toBeInTheDocument();
  expect(screen.getByText("Revoked")).toBeInTheDocument();
  expect(screen.queryByText("REAL")).not.toBeInTheDocument();
});
