import { lazy, Suspense, useRef } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { nextTabIndex } from "../ui/tabsKeyboard";

const HostDetail = lazy(() => import("./HostDetail"));
const Applications = lazy(() => import("./Applications"));
const Activity = lazy(() => import("./Activity"));

const TABS = ["Overview", "Monitoring", "Deployments", "Activity"] as const;
type ServerTab = (typeof TABS)[number];

/**
 * Host detail container with tab routing. Real hosts only: the browser-local
 * simulated registry is not consulted here — every value on this page comes
 * from the control plane.
 */
export default function ServerDetail() {
  const { hostId = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const requested = params.get("tab") ?? "Overview";
  const tab: ServerTab = (TABS as readonly string[]).includes(requested)
    ? (requested as ServerTab)
    : "Overview";
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);

  const select = (next: ServerTab, focus = false) => {
    setParams({ tab: next });
    if (focus) tabRefs.current[TABS.indexOf(next)]?.focus();
  };

  const onKeyDown = (event: React.KeyboardEvent, index: number) => {
    const next = nextTabIndex(event.key, index, TABS.length);
    if (next === null) return;
    event.preventDefault();
    select(TABS[next], true);
  };

  return (
    <div className="space-y-6">
      <div role="tablist" aria-label="Server views" aria-orientation="horizontal" className="flex flex-wrap gap-2 border-b border-border-strong pb-3">
        {TABS.map((t, index) => (
          <button
            key={t}
            ref={(el) => { tabRefs.current[index] = el; }}
            type="button"
            role="tab"
            id={`server-tab-${t}`}
            aria-controls="server-tabpanel"
            aria-selected={tab === t}
            tabIndex={tab === t ? 0 : -1}
            onClick={() => select(t)}
            onKeyDown={(event) => onKeyDown(event, index)}
            className={`rounded-lg px-4 py-2 ${tab === t ? "bg-signal-info/15 text-sky-800" : "text-ink-300"}`}
          >
            {t}
          </button>
        ))}
      </div>
      <section role="tabpanel" id="server-tabpanel" aria-labelledby={`server-tab-${tab}`} tabIndex={0}>
        <Suspense fallback={<p role="status">Loading view…</p>}>
          {tab === "Deployments" ? (
            <Applications key={hostId} selectedHostId={hostId} />
          ) : tab === "Activity" ? (
            <Activity hostId={hostId} />
          ) : tab === "Monitoring" ? (
            <HostDetail key={hostId} view="monitoring" />
          ) : (
            <HostDetail key={hostId} />
          )}
        </Suspense>
      </section>
    </div>
  );
}
