import { createContext, useContext, useEffect, useState } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { api, ApiFailure, refreshCsrf, SAME_ORIGIN_HINT } from '../api/client';
import { clearOperationalSessionState } from '../lib/sessionCleanup';
import type { MeResponse } from '../api/types';

type Session = { user: MeResponse | null; loading: boolean; error: string; reload: () => Promise<MeResponse | null>; logout: () => Promise<void> };
const Context = createContext<Session | null>(null);

export function useSession() { return useContext(Context); }
export function useAdmin() { return useSession()?.user?.role === 'ADMIN'; }

export function SessionProvider({children}: {children: React.ReactNode}) {
  const [user,setUser] = useState<MeResponse | null>(null);
  const [loading,setLoading] = useState(true);
  const [error,setError] = useState('');
  const reload = async (): Promise<MeResponse | null> => {
    setError('');
    try { const me = await api.me(); await refreshCsrf(); setUser(me); return me; }
    catch(e) {
      setUser(null);
      if (!(e instanceof ApiFailure && e.status === 401)) {
        setError(`Cannot verify your session. ${SAME_ORIGIN_HINT}`);
      }
      return null;
    }
    finally { setLoading(false); }
  };
  useEffect(() => {
    void reload();
    const expired = () => {
      // Session is gone: operational tab state belongs to that operator
      // and must not leak into the next sign-in on this tab.
      clearOperationalSessionState();
      setUser(null);
      setError('Your session expired. Please sign in again.');
    };
    window.addEventListener('nimbusops:session-expired',expired);
    return () => window.removeEventListener('nimbusops:session-expired',expired);
  },[]);
  const logout = async () => {
    // On failure this throws and the signed-in state is kept: the UI must
    // not pretend the session ended when the server did not confirm it.
    await api.browserLogout();
    clearOperationalSessionState();
    setUser(null);
    setError('');
  };
  return <Context.Provider value={{user,loading,error,reload,logout}}>{children}</Context.Provider>;
}

export function Protected({children, requireRole}: {children: React.ReactNode; requireRole?: 'ADMIN' | 'VIEWER'}) {
  const session = useSession();
  const location = useLocation();
  if (session?.loading) return <p role="status" className="p-8">Checking session…</p>;
  if (!session?.user) return <Navigate to="/login" replace state={{from:location.pathname}} />;
  if (requireRole && session.user.role !== requireRole && requireRole === 'ADMIN') {
    return <Navigate to="/servers" replace />;
  }
  return <>{children}</>;
}
