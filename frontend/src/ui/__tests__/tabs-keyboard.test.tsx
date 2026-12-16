import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { Tabs } from "../Tabs";
import ServerDetail from "../../views/ServerDetail";

const tabs = [
  { id: "one", label: "One", content: <div>First panel</div> },
  { id: "two", label: "Two", content: <div>Second panel</div> },
  { id: "three", label: "Three", content: <div>Third panel</div> },
];

describe("Tabs keyboard navigation", () => {
  it("arrow keys move selection and focus with roving tabindex, wrapping", () => {
    render(<Tabs tabs={tabs} defaultTab="one" ariaLabel="Example" />);
    const one = screen.getByRole("tab", { name: "One" });
    const two = screen.getByRole("tab", { name: "Two" });
    const three = screen.getByRole("tab", { name: "Three" });
    expect(one).toHaveAttribute("tabindex", "0");
    expect(two).toHaveAttribute("tabindex", "-1");
    expect(screen.getByRole("tablist")).toHaveAttribute("aria-label", "Example");

    one.focus();
    fireEvent.keyDown(one, { key: "ArrowRight" });
    expect(two).toHaveAttribute("aria-selected", "true");
    expect(two).toHaveAttribute("tabindex", "0");
    expect(document.activeElement).toBe(two);
    expect(screen.getByText("Second panel")).toBeInTheDocument();
    expect(screen.getByRole("tabpanel")).toHaveAttribute("aria-labelledby", "tab-two");

    fireEvent.keyDown(two, { key: "ArrowRight" });
    expect(document.activeElement).toBe(three);
    fireEvent.keyDown(three, { key: "ArrowRight" });
    expect(document.activeElement).toBe(one);
    fireEvent.keyDown(one, { key: "ArrowLeft" });
    expect(document.activeElement).toBe(three);
    expect(three).toHaveAttribute("aria-selected", "true");
  });

  it("Home and End jump to first and last tab", () => {
    render(<Tabs tabs={tabs} defaultTab="two" />);
    const two = screen.getByRole("tab", { name: "Two" });
    two.focus();
    fireEvent.keyDown(two, { key: "End" });
    expect(document.activeElement).toBe(screen.getByRole("tab", { name: "Three" }));
    fireEvent.keyDown(screen.getByRole("tab", { name: "Three" }), { key: "Home" });
    expect(document.activeElement).toBe(screen.getByRole("tab", { name: "One" }));
    expect(screen.getByText("First panel")).toBeInTheDocument();
  });

  it("falls back to first tab when defaultTab is not in the tab set", () => {
    render(<Tabs tabs={tabs} defaultTab="missing" />);
    expect(screen.getByRole("tab", { name: "One" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: "One" })).toHaveAttribute("tabindex", "0");
  });
});

describe("ServerDetail tabs keyboard navigation", () => {
  afterEach(() => vi.unstubAllGlobals());
  it("supports arrows/Home/End and validates the tab query param", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => ({
        id: "host-1", hostname: "host-1", status: "ONLINE", docker_enabled: false,
        latest_metrics: null, hosts: [], count: 0, points: [], events: [],
        operations: [], total: 0, containers: [], observed_at: new Date().toISOString(),
        received_at: new Date().toISOString(), age_seconds: 0, host_id: "host-1",
      }),
    })));
    render(
      <MemoryRouter initialEntries={["/servers/host-1?tab=Nope"]}>
        <Routes>
          <Route path="/servers/:hostId" element={<ServerDetail />} />
        </Routes>
      </MemoryRouter>,
    );
    const overview = screen.getByRole("tab", { name: "Overview" });
    expect(overview).toHaveAttribute("aria-selected", "true");
    expect(overview).toHaveAttribute("tabindex", "0");
    overview.focus();
    fireEvent.keyDown(overview, { key: "ArrowRight" });
    const monitoring = screen.getByRole("tab", { name: "Monitoring" });
    expect(monitoring).toHaveAttribute("aria-selected", "true");
    expect(document.activeElement).toBe(monitoring);
    fireEvent.keyDown(monitoring, { key: "End" });
    expect(screen.getByRole("tab", { name: "Activity" })).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(screen.getByRole("tab", { name: "Activity" }), { key: "Home" });
    expect(screen.getByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tabpanel")).toHaveAttribute("aria-labelledby", "server-tab-Overview");
  });
});
