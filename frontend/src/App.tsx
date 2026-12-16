import { lazy, Suspense } from "react";
import { Navigate, Route, Routes, useParams } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { Protected, SessionProvider } from './auth/Session';

// Route-level code splitting: each view ships as its own chunk so the
// initial load only carries the shell + the view actually opened.
const Overview = lazy(() => import("./views/Overview"));
const Applications = lazy(() => import("./views/Applications"));
const Servers = lazy(() => import("./views/Servers"));
const ServerDetail = lazy(() => import("./views/ServerDetail"));
const Onboarding = lazy(() => import("./views/Onboarding"));
const Activity = lazy(() => import("./views/Activity"));
const Settings = lazy(() => import("./views/Settings"));
const Login = lazy(() => import("./views/Login"));

function ViewFallback() {
  return <p role="status" className="p-8">Loading view…</p>;
}

export default function App() {
  return (
    <SessionProvider>
      <Suspense fallback={<ViewFallback />}>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="*" element={<Protected><Console /></Protected>} />
        </Routes>
      </Suspense>
    </SessionProvider>
  );
}

function Console() {
  return (
    <AppShell>
      <Suspense fallback={<ViewFallback />}>
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/hosts/:hostId" element={<LegacyHostRedirect />} />
          <Route path="/servers" element={<Servers />} />
          <Route path="/servers/new" element={<Protected requireRole="ADMIN"><Onboarding /></Protected>} />
          <Route path="/servers/:hostId" element={<ServerDetail />} />
          {/* /deployments is a kept-for-bookmarks alias of /applications. */}
          <Route path="/deployments" element={<Applications />} />
          <Route path="/activity" element={<Activity />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="/applications" element={<Applications />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </AppShell>
  );
}

/** One canonical host URL: keep old bookmarks working. */
function LegacyHostRedirect() {
  const { hostId = "" } = useParams();
  return <Navigate to={`/servers/${encodeURIComponent(hostId)}`} replace />;
}
