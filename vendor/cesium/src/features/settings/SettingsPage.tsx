import { useState, type FormEvent, type ReactNode } from 'react';
import { supabase } from '@/lib/supabase';
import { useAuth, useMe } from '@/auth/AuthProvider';
import { friendlyError } from '@/lib/errors';
import { setPrefs, usePrefs } from '@/lib/prefs';
import { play } from '@/lib/sound';
import { toast } from '@/components/toast';
import { ConfirmDialog } from '@/components/Modal';
import { Footer } from '@/components/Layout';

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="card min-w-0 p-5 sm:p-7">
      <h2 className="text-2xl font-bold">{title}</h2>
      <div className="mt-4">{children}</div>
    </section>
  );
}

function Toggle({ label, desc, checked, onChange }: { label: string; desc?: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex cursor-pointer items-start gap-4 py-2">
      <span className="relative mt-1 inline-flex h-7 w-12 shrink-0 items-center">
        <input type="checkbox" className="peer sr-only" checked={checked} onChange={(e) => onChange(e.target.checked)} />
        <span className="absolute inset-0 rounded-full bg-white/20 transition peer-checked:bg-cs-bright peer-focus-visible:ring-2 peer-focus-visible:ring-cs-soft" />
        <span className="absolute left-1 h-5 w-5 rounded-full bg-white transition peer-checked:translate-x-5" />
      </span>
      <span>
        <span className="block font-bold">{label}</span>
        {desc && <span className="block text-sm text-white/60">{desc}</span>}
      </span>
    </label>
  );
}

export function SettingsPage() {
  const me = useMe();
  const { session, signOut } = useAuth();
  const prefs = usePrefs();
  const [pw, setPw] = useState('');
  const [pw2, setPw2] = useState('');
  const [busy, setBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleteText, setDeleteText] = useState('');

  async function changePassword(e: FormEvent) {
    e.preventDefault();
    if (pw.length < 8) return toast('Use at least 8 characters.', 'error');
    if (pw !== pw2) return toast('Passwords don’t match.', 'error');
    setBusy(true);
    const { error } = await supabase.auth.updateUser({ password: pw });
    setBusy(false);
    if (error) return toast(friendlyError(error), 'error');
    setPw('');
    setPw2('');
    toast('Password updated', 'success');
  }

  return (
    <div>
      <h1 className="text-4xl font-bold sm:text-5xl">Settings</h1>
      <div className="mt-8 grid gap-6 xl:grid-cols-2">
        <Section title="Sound & motion">
          <Toggle label="Sound effects" desc="Dings, buzzers and coin sounds in games." checked={prefs.sound} onChange={(v) => { setPrefs({ sound: v }); if (v) play('coin'); }} />
          <Toggle label="Reduce motion" desc="Turn off bouncy animations." checked={prefs.reduceMotion} onChange={(v) => { setPrefs({ reduceMotion: v }); document.documentElement.classList.toggle('reduce-motion', v); }} />
        </Section>

        <Section title="Account">
          <p className="text-white/70">Signed in as <b className="text-white">{session?.user.email}</b> ({me.role === 'teacher' ? 'teacher' : 'student'} account). This is your Cinnabar account: a new password works everywhere in Cinnabar.</p>
          <form onSubmit={changePassword} className="mt-4 grid gap-3">
            <label className="label" htmlFor="st-pw">New Cinnabar password</label>
            <input id="st-pw" type="password" className="field" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" />
            <input type="password" className="field" value={pw2} onChange={(e) => setPw2(e.target.value)} autoComplete="new-password" placeholder="Confirm new password" aria-label="Confirm new password" />
            <button className="btn-primary justify-self-start" disabled={busy || !pw}>Change password</button>
          </form>
        </Section>

        <Section title="Privacy">
          <ul className="space-y-2 text-white/80">
            <li>• Your profile (name, avatar, bio) is only visible to people in your classes.</li>
            <li>• Teachers can see everything posted in their classes, including chat.</li>
            <li>• Your email is never shown to other students.</li>
            <li>• Grades are only visible to you and your teacher.</li>
          </ul>
        </Section>

        <Section title="Danger zone">
          <p className="text-white/70">
            {me.role === 'teacher'
              ? 'Leaving games permanently deletes your game classes, their assignments, grades, chat and question sets. Your Cinnabar account and Drive files stay.'
              : 'Leaving games permanently removes your coins, items, grades and class memberships. Your Cinnabar account and Drive files stay.'}
          </p>
          <div className="mt-4 flex flex-wrap gap-3">
            <button className="btn-ghost" onClick={async () => { await signOut(); window.top!.location.href = new URL('../../index.html', window.location.href).href; }}>Log out</button>
            <button className="btn-danger" onClick={() => setConfirmDelete(true)}>Leave games</button>
          </div>
        </Section>
      </div>
      <ConfirmDialog
        open={confirmDelete}
        title="Leave games and delete your game data?"
        body={
          <div>
            <p>This can’t be undone. Type <b>DELETE</b> to confirm.</p>
            <input className="field mt-3" value={deleteText} onChange={(e) => setDeleteText(e.target.value)} aria-label="Type DELETE to confirm" />
          </div>
        }
        confirmLabel="Leave games"
        danger
        busy={busy}
        onClose={() => { setConfirmDelete(false); setDeleteText(''); }}
        onConfirm={async () => {
          if (deleteText !== 'DELETE') return toast('Type DELETE to confirm.', 'error');
          setBusy(true);
          const { error } = await supabase.rpc('ce_delete_my_account');
          setBusy(false);
          if (error) return toast(friendlyError(error), 'error');
          await signOut();
          window.location.reload();
        }}
      />
      <Footer />
    </div>
  );
}
