import { useState } from 'react';
import { Link } from 'react-router';
import { useQuery } from '@tanstack/react-query';
import { supabase } from '@/lib/supabase';
import { useAuth, useMe } from '@/auth/AuthProvider';
import { friendlyError } from '@/lib/errors';
import { toast } from '@/components/toast';
import { Footer } from '@/components/Layout';
import { Avatar, AVATAR_COLORS } from '@/features/avatar/Avatar';
import { MedalArt } from '@/features/avatar/art';
import { lookFromProfile } from '@/lib/types';
import { pct, timeAgo } from '@/lib/format';
import { useMyClasses } from '@/lib/queries';
import clsx from 'clsx';

const REASON: Record<string, string> = {
  welcome_bonus: 'Welcome bonus', daily_reward: 'Daily reward', assignment: 'Assignment', live_game: 'Live game',
  pack: 'Opened a capsule', item: 'Bought an item', duplicate_refund: 'Duplicate refund',
};

export function levelFor(xp: number): { level: number; into: number; need: number } {
  let level = 1;
  let need = 200;
  let rest = xp;
  while (rest >= need) {
    rest -= need;
    level += 1;
    need = Math.round(need * 1.25);
  }
  return { level, into: rest, need };
}

export function ProfilePage() {
  const me = useMe();
  const { refreshProfile } = useAuth();
  const classes = useMyClasses();
  const [name, setName] = useState(me.display_name);
  const [bio, setBio] = useState(me.bio);
  const [busy, setBusy] = useState(false);
  const isTeacher = me.role === 'teacher';

  const ledger = useQuery({
    queryKey: ['ledger', me.id],
    enabled: !isTeacher,
    queryFn: async () => {
      const { data, error } = await supabase.from('ce_coin_ledger').select('*').eq('user_id', me.id).order('created_at', { ascending: false }).limit(12);
      if (error) throw error;
      return data;
    },
  });
  const medals = useQuery({
    queryKey: ['medals', me.id],
    queryFn: async () => {
      const { data, error } = await supabase.from('ce_inventory').select('item_id, first_acquired_at').eq('user_id', me.id).like('item_id', 'medal_%');
      if (error) throw error;
      return data;
    },
  });
  const sets = useQuery({
    queryKey: ['my-sets-count', me.id],
    enabled: isTeacher,
    queryFn: async () => {
      const { count, error } = await supabase.from('ce_question_sets').select('id', { count: 'exact', head: true }).eq('owner_id', me.id);
      if (error) throw error;
      return count ?? 0;
    },
  });

  async function save() {
    setBusy(true);
    const { error } = await supabase.from('ce_profiles').update({ display_name: name.trim(), bio: bio.trim() }).eq('id', me.id);
    setBusy(false);
    if (error) return toast(friendlyError(error), 'error');
    toast('Profile saved', 'success');
    await refreshProfile();
  }

  const lvl = levelFor(me.xp);
  const accuracy = me.questions_answered ? (me.questions_correct / me.questions_answered) * 100 : null;
  const stats = isTeacher
    ? [
        ['Classes', classes.data?.length ?? 0],
        ['Question sets', sets.data ?? 0],
      ]
    : [
        ['Level', lvl.level],
        ['Coins', me.coins.toLocaleString()],
        ['Live games', me.games_played],
        ['Wins', me.games_won],
        ['Assignments', me.assignments_done],
        ['Accuracy', pct(accuracy, 0)],
        ['Correct answers', me.questions_correct.toLocaleString()],
        ['Daily streak', `${me.daily_streak} day${me.daily_streak === 1 ? '' : 's'}`],
      ];

  return (
    <div>
      <div className="flex flex-col items-center gap-8 md:flex-row md:items-start">
        <div className="flex flex-col items-center gap-3">
          <Avatar look={lookFromProfile(me)} size={220} ring showMedal />
          {!isTeacher ? (
            <Link to="/stuff/clothes" className="btn-ghost btn-sm">Customize in My Stuff</Link>
          ) : (
            <div className="flex flex-wrap justify-center gap-2" role="radiogroup" aria-label="Avatar color">
              {AVATAR_COLORS.map((c) => (
                <button key={c} role="radio" aria-checked={me.avatar_color === c} aria-label={c} onClick={async () => {
                  const { error } = await supabase.from('ce_profiles').update({ avatar_color: c }).eq('id', me.id);
                  if (error) return toast(friendlyError(error), 'error');
                  await refreshProfile();
                }} className={clsx('h-7 w-7 rounded-full border', me.avatar_color === c ? 'border-white' : 'border-transparent')} style={{ background: c }} />
              ))}
            </div>
          )}
        </div>
        <div className="w-full min-w-0 flex-1">
          <p className="text-sm font-bold text-cs-soft">{isTeacher ? 'Teacher' : `Level ${lvl.level} student`}</p>
          <h1 className="text-4xl font-bold sm:text-5xl">{me.display_name}</h1>
          {!isTeacher && (
            <div className="mt-3 max-w-md">
              <div className="h-3 overflow-hidden rounded-full bg-white/10"><div className="h-full bg-cs-soft" style={{ width: `${(lvl.into / lvl.need) * 100}%` }} /></div>
              <p className="mt-1 text-xs text-white/60">{lvl.into} / {lvl.need} XP to level {lvl.level + 1}</p>
            </div>
          )}
          <div className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
            {stats.map(([label, value]) => (
              <div key={String(label)} className="card px-4 py-3">
                <p className="text-xs text-white/50">{label}</p>
                <p className="text-2xl font-bold">{value}</p>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="mt-10 grid gap-8 lg:grid-cols-2">
        <section className="card p-5">
          <h2 className="text-2xl font-bold">Edit profile</h2>
          <div className="mt-4 grid gap-4">
            <div>
              <label className="label" htmlFor="pf-name">Display name</label>
              <input id="pf-name" className="field" maxLength={40} value={name} onChange={(e) => setName(e.target.value)} />
            </div>
            <div>
              <label className="label" htmlFor="pf-bio">Bio</label>
              <textarea id="pf-bio" className="field" rows={2} maxLength={160} value={bio} onChange={(e) => setBio(e.target.value)} placeholder="Say something about yourself (visible to classmates)" />
            </div>
            <button className="btn-primary justify-self-start" onClick={save} disabled={busy || !name.trim() || (name === me.display_name && bio === me.bio)}>{busy ? 'Saving…' : 'Save'}</button>
          </div>
        </section>
        <section className="card p-5">
          <h2 className="text-2xl font-bold">Medals</h2>
          {!medals.data?.length ? (
            <p className="mt-3 text-white/60">No medals yet. Play games and finish assignments to earn them.</p>
          ) : (
            <div className="mt-3 flex flex-wrap gap-3">
              {medals.data.map((m) => (
                <div key={m.item_id} className="flex flex-col items-center" title={`Earned ${timeAgo(m.first_acquired_at)}`}>
                  <MedalArt id={m.item_id} size={64} />
                </div>
              ))}
            </div>
          )}
          {!isTeacher && <Link to="/stuff/medals" className="nav-link mt-3 inline-block text-sm">See all medals</Link>}
        </section>
        {!isTeacher && (
          <section className="card p-5 lg:col-span-2">
            <h2 className="text-2xl font-bold">Coin history</h2>
            <ul className="mt-3 divide-y divide-white/10">
              {ledger.data?.map((l) => (
                <li key={l.id} className="flex justify-between py-2">
                  <span>{REASON[l.reason] ?? l.reason} <span className="ml-2 text-sm text-white/50">{timeAgo(l.created_at)}</span></span>
                  <b className={l.delta > 0 ? 'text-green-300' : 'text-red-300'}>{l.delta > 0 ? '+' : ''}{l.delta}</b>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
      <Footer />
    </div>
  );
}
