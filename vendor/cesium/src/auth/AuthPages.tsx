import { useState, type FormEvent, type ReactNode } from 'react';
import { Navigate, useSearchParams } from 'react-router';
import type { SupabaseClient } from '@supabase/supabase-js';
import clsx from 'clsx';
import { supabase } from '@/lib/supabase';
import { friendlyError } from '@/lib/errors';
import { Logo } from '@/components/Logo';
import { Aurora } from '@/components/Aurora';
import { useAuth } from './AuthProvider';
import { Backpack, GraduationCap } from 'lucide-react';

function AuthShell({ title, subtitle, children }: { title: string; subtitle?: string; children: ReactNode }) {
  return (
    <div className="flex min-h-[var(--app-h)] flex-col items-center justify-center px-4 py-10">
      <Aurora />
      <div className="mb-6 flex flex-col items-center gap-3">
        <Logo size={96} />
        <span className="text-4xl font-bold tracking-tight">Play</span>
      </div>
      <div className="w-full max-w-md rounded-xl border border-white/90 bg-black/80 p-7 sm:p-9">
        <h1 className="text-3xl font-bold">{title}</h1>
        {subtitle && <p className="mt-1 text-white/70">{subtitle}</p>}
        <div className="mt-6">{children}</div>
      </div>
      <p className="mt-8 text-center text-white/70"></p>
    </div>
  );
}

function FormError({ msg }: { msg: string | null }) {
  if (!msg) return null;
  return <p role="alert" className="rounded-xl border-2 border-red-400/70 bg-red-950/60 px-3 py-2 text-sm text-red-100">{msg}</p>;
}

/** Cinnabar page that signs people in; Cesium itself has no password screens any more. */
const cinnabarHome = () => new URL('../../play.html', window.location.href).href;
function toCinnabar() { (window.top ?? window).location.href = cinnabarHome(); }

export function LoginPage() {
  const { session } = useAuth();
  const [params] = useSearchParams();
  if (session) return <Navigate to={params.get('next') || '/'} replace />;
  return (
    <AuthShell title="Sign in with Cinnabar" subtitle="Sign in with your Cinnabar school account.">
      <button className="btn-primary w-full py-3 text-lg" onClick={toCinnabar}>Sign in</button>
    </AuthShell>
  );
}

/** Signed in, but the Cinnabar account isn't a school account. */
export function NotEduPage() {
  const { refreshProfile, signOut } = useAuth();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function turnOn() {
    setBusy(true); setError(null);
    const { data: u } = await supabase.auth.getUser();
    const { error: err } = await (supabase as unknown as SupabaseClient).from('profiles').update({ edu: true }).eq('id', u.user?.id ?? '');
    setBusy(false);
    if (err) return setError(friendlyError(err));
    await refreshProfile();
  }
  return (
    <AuthShell title="Games are for school accounts" subtitle="Classes, game-based assignments and a gradebook for students and teachers.">
      <div className="flex flex-col gap-4">
        <p className="text-white/80">This Cinnabar account isn't a school account. Turn it into one if you're a student or a teacher. Your Drive, Docs and other Cinnabar files aren't affected.</p>
        <FormError msg={error} />
        <button className="btn-primary py-3 text-lg" disabled={busy} onClick={turnOn}>{busy ? 'Turning on…' : 'This is a school account'}</button>
        <button className="nav-link text-sm" onClick={() => signOut().then(toCinnabar)}>Use a different account</button>
      </div>
    </AuthShell>
  );
}

/** School account without a Cesium profile yet: pick student or teacher once. */
export function EnrollPage() {
  const { refreshProfile } = useAuth();
  const [role, setRole] = useState<'student' | 'teacher'>('student');
  const [name, setName] = useState('');
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (name.trim().length > 40) return setError('Display names can be up to 40 characters.');
    setBusy(true);
    const { error: err } = await supabase.rpc('ce_enroll' as never, { p_role: role, p_name: name.trim() || null, p_teacher_code: code.trim() || null } as never);
    setBusy(false);
    if (err) return setError(friendlyError(err));
    await refreshProfile();
  }

  return (
    <AuthShell title="Welcome to Play" subtitle="One quick question first.">
      <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
        <div className="grid grid-cols-2 gap-3" role="radiogroup" aria-label="I am a">
          {(['student', 'teacher'] as const).map((r) => (
            <button
              type="button"
              key={r}
              role="radio"
              aria-checked={role === r}
              onClick={() => setRole(r)}
              className={clsx(
                'rounded-xl border px-3 py-4 text-center font-bold capitalize transition',
                role === r ? 'border-cs-soft bg-cs/40' : 'border-line/40 hover:border-white/70',
              )}
            >
              {r === 'student' ? <Backpack size={28} aria-hidden className="mx-auto mb-1" /> : <GraduationCap size={28} aria-hidden className="mx-auto mb-1" />}
              I'm a {r}
            </button>
          ))}
        </div>
        <div>
          <label className="label" htmlFor="name">{role === 'teacher' ? 'Name students will see (e.g. Ms. Rivera)' : 'Display name'} <span className="font-normal text-white/50">(blank uses your Cinnabar name)</span></label>
          <input id="name" className="field" maxLength={40} value={name} onChange={(e) => setName(e.target.value)} autoComplete="nickname" />
        </div>
        {role === 'teacher' && (
          <div>
            <label className="label" htmlFor="code">Teacher access code <span className="font-normal text-white/50">(if your school uses one)</span></label>
            <input id="code" className="field" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="off" />
          </div>
        )}
        <FormError msg={error} />
        <button className="btn-primary mt-1 py-3 text-lg" disabled={busy}>{busy ? 'Setting up…' : 'Start'}</button>
        <p className="text-sm text-white/60">Be respectful. Chat and posts are visible to your teacher.</p>
      </form>
    </AuthShell>
  );
}

export const SignupPage = () => <Navigate to="/" replace />;
export const ForgotPasswordPage = () => <Navigate to="/login" replace />;
export const ResetPasswordPage = () => <Navigate to="/login" replace />;
