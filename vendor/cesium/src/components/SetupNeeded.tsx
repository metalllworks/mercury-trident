import { Aurora } from './Aurora';
import { Logo } from './Logo';

/** Shown when the app was built without Supabase keys. */
export function SetupNeeded() {
  return (
    <div className="flex min-h-[var(--app-h)] items-center justify-center p-6">
      <Aurora />
      <div className="max-w-xl rounded-xl border border-white/90 bg-black/80 p-8">
        <Logo size={72} />
        <h1 className="mt-4 text-3xl font-bold">Almost there</h1>
        <p className="mt-3 text-white/80">
          Games aren&apos;t connected to a database yet. Add your Supabase project URL and anon key as
          <code className="mx-1 rounded bg-white/10 px-1.5">VITE_SUPABASE_URL</code> and
          <code className="mx-1 rounded bg-white/10 px-1.5">VITE_SUPABASE_ANON_KEY</code>
          (in <code className="rounded bg-white/10 px-1.5">.env.local</code> or your host&apos;s environment settings), then rebuild.
        </p>
        <p className="mt-3 text-white/60">The README has step-by-step instructions.</p>
      </div>
    </div>
  );
}
