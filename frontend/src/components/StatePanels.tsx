/** Full-panel state views: loading, empty, error, API down. */
import { Link } from "react-router-dom";
import { guidanceFor, type GuidanceAction } from "../lib/errorGuidance";
export { InlineAlert } from "../ui/InlineAlert";

export function LoadingPanel({ label = "Loading" }: { label?: string }) {
  return (
    <div className="rounded-2xl border border-border-strong bg-surface-3/80 p-10 text-center shadow-sm" data-testid="loading-panel">
      <div className="mx-auto h-6 w-6 animate-spin rounded-full border-2 border-sky-200 border-t-sky-500" />
      <p className="mt-3 text-sm text-ink-300">{label}…</p>
    </div>
  );
}

export function EmptyPanel({ title, detail }: { title: string; detail?: string }) {
  return (
    <div className="rounded-2xl border border-dashed border-border-strong bg-surface-2/70 p-10 text-center" data-testid="empty-panel">
      <p className="text-sm font-medium text-ink-200">{title}</p>
      {detail && <p className="mt-1 text-xs text-ink-400">{detail}</p>}
    </div>
  );
}

export interface ErrorPanelProps {
  error?: unknown;
  title?: string;
  detail?: string;
  code?: string;
  action?: GuidanceAction;
  onRetry?: () => void;
}

export function ErrorPanel({
  error,
  title: propTitle,
  detail: propDetail,
  code: propCode,
  action: propAction,
  onRetry,
}: ErrorPanelProps) {
  const guidance = error ? guidanceFor(error) : undefined;
  const displayTitle = propTitle || guidance?.title || "An error occurred";
  const displayDetail = propDetail || guidance?.detail;
  const displayCode = propCode || guidance?.code;
  const displayAction = propAction || guidance?.action;

  return (
    <div className="rounded-lg border border-signal-bad/40 bg-signal-bad/5 p-10 text-center" data-testid="error-panel" role="alert">
      <p className="text-sm font-medium text-red-700">{displayTitle}</p>
      {displayDetail && <p className="mt-1 text-xs text-ink-300">{displayDetail}</p>}
      {displayCode && (
        <p className="mt-2 font-mono text-xs text-ink-400 select-all">
          Code: <code>{displayCode}</code>
        </p>
      )}
      <div className="mt-4 flex flex-wrap items-center justify-center gap-3">
        {onRetry && (
          <button
            onClick={onRetry}
            className="nimbus-quiet-button rounded-lg border border-border-strong bg-surface-1 px-3 py-1.5 text-xs text-ink-100 hover:bg-sky-50 focus-visible:outline-2 focus-visible:outline-sky-400"
          >
            Retry
          </button>
        )}
        {displayAction?.to ? (
          <Link
            to={displayAction.to}
            className="rounded-lg border border-sky-600 bg-sky-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-sky-700 focus-visible:outline-2 focus-visible:outline-sky-400"
          >
            {displayAction.label}
          </Link>
        ) : displayAction && displayAction.kind !== "refetch" ? (
          <button
            type="button"
            className="nimbus-quiet-button rounded-lg border border-border-strong bg-surface-1 px-3 py-1.5 text-xs text-ink-100 hover:bg-sky-50 focus-visible:outline-2 focus-visible:outline-sky-400"
          >
            {displayAction.label}
          </button>
        ) : null}
      </div>
    </div>
  );
}
