import { useState } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { api } from '../api/client';
import { useSession } from '../auth/Session';
import { NimbusMark, CloudBackdrop } from '../components/CloudMotif';

export default function Login() {
  const session = useSession();
  const location = useLocation();
  const [username,setUsername] = useState('');
  const [password,setPassword] = useState('');
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState('');
  const from = location.state?.from;
  if (session?.user) return <Navigate to={typeof from === 'string' && from.startsWith('/') && !from.startsWith('//') && from !== '/login' ? from : '/'} replace />;
  return <main className="relative min-h-screen grid place-items-center px-6">
    <CloudBackdrop />
    <section className="relative z-[1] w-full max-w-md rounded-2xl border border-border-strong bg-surface-3/85 p-8 shadow-cloud-lg backdrop-blur">
    <p className="flex items-center gap-2 text-xs uppercase tracking-widest text-sky-700"><NimbusMark size={22} />NimbusOps — Infrastructure console</p>
    <h1 className="nimbus-title mt-4 text-2xl font-semibold text-ink-50">Sign in to NimbusOps</h1>
    <p className="mt-2 text-sm text-ink-300">Use your operator account. Viewer accounts have read-only access.</p>
    <form className="mt-6 space-y-4" onSubmit={async e => {e.preventDefault();setBusy(true);setError('');try {await api.browserLogin(username,password);setPassword('');await session?.reload();} catch(e) {setError(e instanceof Error?e.message:'Sign-in failed.');setPassword('');} finally {setBusy(false);} }}>
      <label className="block text-sm font-semibold text-ink-200">Username<input required autoComplete="username" value={username} onChange={e=>setUsername(e.target.value)} className="nimbus-control mt-2 w-full rounded-lg border border-border-strong bg-surface-1 p-3 text-ink-100 focus:border-sky-400 focus:outline-none focus:ring-2 focus:ring-sky-200" /></label>
      <label className="block text-sm font-semibold text-ink-200">Password<input required type="password" autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)} className="nimbus-control mt-2 w-full rounded-lg border border-border-strong bg-surface-1 p-3 text-ink-100 focus:border-sky-400 focus:outline-none focus:ring-2 focus:ring-sky-200" /></label>
      {(error || session?.error) && <p role="alert" className="text-sm text-red-700">{error || session?.error}</p>}
      <button disabled={busy || session?.loading} className="w-full rounded-xl bg-sky-600 p-3 font-semibold text-white shadow-cloud transition-colors hover:bg-sky-700 disabled:opacity-50">{busy?'Signing in…':'Sign in'}</button>
    </form>
  </section></main>;
}
