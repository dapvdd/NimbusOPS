import { useState } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { api, ApiFailure, SAME_ORIGIN_HINT } from '../api/client';
import { useSession } from '../auth/Session';
import { safeReturnPath } from '../lib/safeUrl';
import { NimbusMark, CloudBackdrop } from '../components/CloudMotif';

export default function Login() {
  const session = useSession();
  const location = useLocation();
  const [username,setUsername] = useState('');
  const [password,setPassword] = useState('');
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState('');
  const from = safeReturnPath(location.state?.from);
  if (session?.user) return <Navigate to={from} replace />;
  const shownError = error || session?.error || '';
  return <main id="main-content" tabIndex={-1} className="relative min-h-screen grid place-items-center px-6">
    <CloudBackdrop />
    <section className="relative z-[1] w-full max-w-md rounded-2xl border border-border-strong bg-surface-3/85 p-8 shadow-cloud-lg backdrop-blur">
    <p className="flex items-center gap-2 text-xs uppercase tracking-widest text-sky-700"><NimbusMark size={22} />NimbusOps — Infrastructure console</p>
    <h1 className="nimbus-title mt-4 text-2xl font-semibold text-ink-50">Sign in to NimbusOps</h1>
    <p className="mt-2 text-sm text-ink-300">Use your operator account. Viewer accounts have read-only access.</p>
    <form className="mt-6 space-y-4" onSubmit={async e => {
      e.preventDefault(); setBusy(true); setError('');
      try {
        await api.browserLogin(username,password);
        setPassword('');
        const me = await session?.reload();
        if (!me) {
          // Login POST succeeded but the session cookie was not accepted
          // on the follow-up request: classic cross-origin / Secure-cookie
          // mismatch. Say so instead of silently staying on the form.
          setError(`Signed in, but the session cookie was not accepted by this browser. ${SAME_ORIGIN_HINT} A Secure session cookie also requires HTTPS (or loopback).`);
        }
      } catch(err) {
        setPassword('');
        if (err instanceof ApiFailure && err.kind === 'network') {
          setError(`Sign-in could not reach the API from this origin. ${SAME_ORIGIN_HINT}`);
        } else {
          setError(err instanceof Error ? err.message : 'Sign-in failed.');
        }
      } finally { setBusy(false); }
    }}>
      <label htmlFor="login-username" className="block text-sm font-semibold text-ink-200">Username<input id="login-username" required autoComplete="username" value={username} onChange={e=>setUsername(e.target.value)} aria-invalid={shownError ? true : undefined} aria-describedby={shownError ? 'login-error' : undefined} className="nimbus-control mt-2 w-full rounded-lg border border-border-strong bg-surface-1 p-3 text-ink-100 focus:border-sky-400 focus:outline-none focus:ring-2 focus:ring-sky-200" /></label>
      <label htmlFor="login-password" className="block text-sm font-semibold text-ink-200">Password<input id="login-password" required type="password" autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)} aria-invalid={shownError ? true : undefined} aria-describedby={shownError ? 'login-error' : undefined} className="nimbus-control mt-2 w-full rounded-lg border border-border-strong bg-surface-1 p-3 text-ink-100 focus:border-sky-400 focus:outline-none focus:ring-2 focus:ring-sky-200" /></label>
      {shownError && <p id="login-error" role="alert" className="text-sm text-red-700">{shownError}</p>}
      <button disabled={busy || session?.loading} className="w-full rounded-xl bg-sky-600 p-3 font-semibold text-white shadow-cloud transition-colors hover:bg-sky-700 disabled:opacity-50">{busy?'Signing in…':'Sign in'}</button>
    </form>
  </section></main>;
}
