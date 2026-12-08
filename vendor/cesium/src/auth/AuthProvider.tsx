import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import type { Session, SupabaseClient } from '@supabase/supabase-js';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { supabase } from '@/lib/supabase';
import type { Profile } from '@/lib/types';

interface AuthState {
  session: Session | null;
  loading: boolean;
  profile: Profile | null;
  profileLoading: boolean;
  profileError: unknown;
  isTeacher: boolean;
  isAdmin: boolean;
  /** Cinnabar profiles.edu: only school accounts can use Cesium */
  edu: boolean;
  signOut: () => Promise<void>;
  refreshProfile: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true);
  const qc = useQueryClient();

  useEffect(() => {
    let mounted = true;
    supabase.auth.getSession().then(({ data }) => {
      if (!mounted) return;
      setSession(data.session);
      setLoading(false);
    });
    const { data: sub } = supabase.auth.onAuthStateChange((event, s) => {
      setSession(s);
      setLoading(false);
      if (event === 'SIGNED_OUT') qc.clear();
      if (s?.access_token) void supabase.realtime.setAuth(s.access_token);
    });
    return () => {
      mounted = false;
      sub.subscription.unsubscribe();
    };
  }, [qc]);

  const uid = session?.user.id ?? null;
  const profileQuery = useQuery({
    queryKey: ['profile', uid],
    enabled: !!uid,
    queryFn: async () => {
      // Cinnabar account first (is it a school account?), then the Cesium profile, which ce_enroll makes.
      const [{ data: acct, error: e1 }, { data, error: e2 }] = await Promise.all([
        (supabase as unknown as SupabaseClient).from('profiles').select('edu').eq('id', uid!).maybeSingle(),
        supabase.from('ce_profiles').select('*').eq('id', uid!).maybeSingle(),
      ]);
      if (e1) throw e1;
      if (e2) throw e2;
      return { edu: (acct as { edu?: boolean } | null)?.edu === true, profile: data };
    },
    staleTime: 15_000,
  });

  const value = useMemo<AuthState>(
    () => ({
      session,
      loading,
      profile: profileQuery.data?.profile ?? null,
      edu: profileQuery.data?.edu === true,
      profileLoading: !!uid && profileQuery.isPending,
      profileError: profileQuery.error,
      isTeacher: profileQuery.data?.profile?.role === 'teacher',
      isAdmin: profileQuery.data?.profile?.is_admin === true,
      signOut: async () => {
        await supabase.auth.signOut();
      },
      refreshProfile: async () => {
        await qc.invalidateQueries({ queryKey: ['profile', uid] });
      },
    }),
    [session, loading, profileQuery.data, profileQuery.isPending, profileQuery.error, uid, qc],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}

/** For components that only render when signed in with a loaded profile. */
export function useMe(): Profile {
  const { profile } = useAuth();
  if (!profile) throw new Error('useMe called without a profile');
  return profile;
}
