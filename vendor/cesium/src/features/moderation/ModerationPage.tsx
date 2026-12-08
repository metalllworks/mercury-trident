import { useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import clsx from 'clsx';
import { supabase } from '@/lib/supabase';
import { useMyClasses, useRoster } from '@/lib/queries';
import { useProfiles, UNKNOWN_LOOK } from '@/lib/useProfiles';
import { friendlyError } from '@/lib/errors';
import { dateTime, timeAgo } from '@/lib/format';
import { toast } from '@/components/toast';
import { PageLoader } from '@/components/Spinner';
import { EmptyState } from '@/components/EmptyState';
import { Footer } from '@/components/Layout';
import { Avatar } from '@/features/avatar/Avatar';
import { lookFromProfile, type Report } from '@/lib/types';
import { MuteMenu } from '@/features/classes/PeopleTab';

type Tab = 'reports' | 'flagged' | 'students' | 'log';

export function ModerationPage() {
  const classes = useMyClasses();
  const [params, setParams] = useSearchParams();
  const [tab, setTab] = useState<Tab>('reports');
  const qc = useQueryClient();
  const classId = params.get('class') ?? classes.data?.[0]?.id;
  const cls = classes.data?.find((c) => c.id === classId);

  const reports = useQuery({
    queryKey: ['reports', classId],
    enabled: !!classId,
    queryFn: async () => {
      const { data, error } = await supabase.from('ce_reports').select('*').eq('class_id', classId!).order('created_at', { ascending: false }).limit(100);
      if (error) throw error;
      return data;
    },
  });
  const flagged = useQuery({
    queryKey: ['flagged', classId],
    enabled: !!classId && tab === 'flagged',
    queryFn: async () => {
      const { data, error } = await supabase.from('ce_chat_messages').select('*').eq('class_id', classId!).eq('was_filtered', true).order('created_at', { ascending: false }).limit(100);
      if (error) throw error;
      return data;
    },
  });
  const log = useQuery({
    queryKey: ['modlog', classId],
    enabled: !!classId && tab === 'log',
    queryFn: async () => {
      const { data, error } = await supabase.from('ce_moderation_log').select('*').eq('class_id', classId!).order('created_at', { ascending: false }).limit(100);
      if (error) throw error;
      return data;
    },
  });
  const roster = useRoster(classId);
  const people = useProfiles([
    ...(reports.data ?? []).flatMap((r) => [r.reporter_id, r.target_user ?? '']).filter(Boolean),
    ...(flagged.data ?? []).map((m) => m.author_id),
    ...(log.data ?? []).map((l) => l.target_user ?? '').filter(Boolean),
  ]);
  const name = (id: string | null) => (id ? people.data?.get(id)?.display_name ?? '…' : '—');

  if (classes.isLoading) return <PageLoader />;
  if (!classes.data?.length) return <EmptyState>Create a class first.</EmptyState>;

  const open = reports.data?.filter((r) => r.status === 'open') ?? [];

  async function resolve(r: Report, status: 'resolved' | 'dismissed', removeContent = false) {
    if (removeContent) {
      const res =
        r.target_kind === 'chat' ? await supabase.from('ce_chat_messages').update({ deleted_at: new Date().toISOString() }).eq('id', r.target_id)
        : r.target_kind === 'post' ? await supabase.from('ce_stream_posts').delete().eq('id', r.target_id)
        : r.target_kind === 'reply' ? await supabase.from('ce_stream_replies').delete().eq('id', r.target_id)
        : { error: null };
      if (res.error && !/already removed/i.test(res.error.message)) return toast(friendlyError(res.error), 'error');
    }
    const { error } = await supabase.from('ce_reports').update({ status }).eq('id', r.id);
    if (error) return toast(friendlyError(error), 'error');
    void qc.invalidateQueries({ queryKey: ['reports', classId] });
  }

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-4xl font-bold sm:text-5xl">Moderation</h1>
        <select className="field w-auto" value={classId} onChange={(e) => setParams({ class: e.target.value })} aria-label="Class">
          {classes.data.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.period})</option>)}
        </select>
      </div>
      {cls && (
        <p className="mt-2 text-white/70">
          Chat is <b>{cls.chat_enabled ? 'on' : 'paused'}</b>, student posts are <b>{cls.students_can_post ? 'allowed' : 'off'}</b>, {cls.banned_words.length} extra blocked word{cls.banned_words.length === 1 ? '' : 's'}.{' '}
          <Link to={`/classes/${cls.id}?tab=settings`} className="nav-link">change</Link>, <Link to={`/chat/${cls.id}`} className="nav-link">open chat</Link>
        </p>
      )}
      <nav className="mt-6 flex gap-2 overflow-x-auto" role="tablist">
        {([['reports', `Reports${open.length ? ` (${open.length})` : ''}`], ['flagged', 'Filtered messages'], ['students', 'Students & mutes'], ['log', 'Activity log']] as const).map(([t, l]) => (
          <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)} className={clsx('btn btn-sm shrink-0 border-2', tab === t ? 'border-cs-soft bg-cs/40' : 'border-white/20')}>{l}</button>
        ))}
      </nav>

      <div className="mt-6">
        {tab === 'reports' && (
          reports.isLoading ? <PageLoader /> : !reports.data?.length ? <EmptyState>No reports.</EmptyState> : (
            <ul className="space-y-3">
              {reports.data.map((r) => (
                <li key={r.id} className={clsx('rounded-xl border-2 p-4', r.status === 'open' ? 'border-amber-400/60 bg-amber-950/20' : 'border-white/10 bg-black/40 opacity-70')}>
                  <div className="flex flex-wrap items-center gap-2 text-sm text-white/70">
                    <span className="rounded-full bg-white/10 px-2 py-0.5 text-xs font-bold">{r.target_kind}</span>
                    <span><b className="text-white">{name(r.reporter_id)}</b> reported <b className="text-white">{name(r.target_user)}</b></span>
                    <span className="text-white/50">{timeAgo(r.created_at)}</span>
                    {r.status !== 'open' && <span className="ml-auto text-xs">{r.status}</span>}
                  </div>
                  <p className="mt-2 rounded-xl bg-black/50 p-3">“{r.excerpt}”</p>
                  <p className="mt-2 text-sm">Reason: {r.reason}</p>
                  {r.status === 'open' && (
                    <div className="mt-3 flex flex-wrap gap-2">
                      {r.target_kind !== 'user' && <button className="btn-danger btn-sm" onClick={() => resolve(r, 'resolved', true)}>Remove it</button>}
                      {r.target_user && <button className="btn-ghost btn-sm" onClick={async () => {
                        const { error } = await supabase.rpc('ce_set_mute', { p_class: r.class_id, p_user: r.target_user!, p_minutes: 1440 });
                        if (error) return toast(friendlyError(error), 'error');
                        toast(`${name(r.target_user)} muted for 1 day`, 'success');
                        void qc.invalidateQueries({ queryKey: ['roster', classId] });
                      }}>Mute author 1 day</button>}
                      <button className="btn-ghost btn-sm" onClick={() => resolve(r, 'resolved')}>Mark handled</button>
                      <button className="btn-ghost btn-sm" onClick={() => resolve(r, 'dismissed')}>Dismiss</button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )
        )}
        {tab === 'flagged' && (
          flagged.isLoading ? <PageLoader /> : !flagged.data?.length ? <EmptyState>No filtered messages.</EmptyState> : (
            <ul className="divide-y divide-white/10 rounded-xl border-2 border-white/10 bg-black/40">
              {flagged.data.map((m) => (
                <li key={m.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
                  <Avatar look={people.data?.get(m.author_id)?.look ?? UNKNOWN_LOOK} size={32} />
                  <span className="font-bold">{name(m.author_id)}</span>
                  <span className={clsx('flex-1', m.deleted_at && 'italic text-white/40')}>{m.body}</span>
                  <span className="text-xs text-white/50">{dateTime(m.created_at)}</span>
                  {!m.deleted_at && <button className="btn-ghost btn-sm" onClick={async () => {
                    const { error } = await supabase.from('ce_chat_messages').update({ deleted_at: new Date().toISOString() }).eq('id', m.id);
                    if (error) return toast(friendlyError(error), 'error');
                    void qc.invalidateQueries({ queryKey: ['flagged', classId] });
                  }}>Delete</button>}
                </li>
              ))}
            </ul>
          )
        )}
        {tab === 'students' && (
          roster.isLoading ? <PageLoader /> : !roster.data?.length ? <EmptyState>No students.</EmptyState> : (
            <ul className="divide-y divide-white/10 rounded-xl border-2 border-white/10 bg-black/40">
              {roster.data.map((s) => {
                const muted = s.muted_until && new Date(s.muted_until).getTime() > Date.now();
                return (
                  <li key={s.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
                    <Avatar look={lookFromProfile(s)} size={36} />
                    <span className="flex-1 font-bold">{s.display_name}{muted && <span className="ml-2 text-xs text-amber-300">muted until {dateTime(s.muted_until)}</span>}</span>
                    <MuteMenu classId={classId!} student={s} onDone={() => qc.invalidateQueries({ queryKey: ['roster', classId] })} />
                  </li>
                );
              })}
            </ul>
          )
        )}
        {tab === 'log' && (
          log.isLoading ? <PageLoader /> : !log.data?.length ? <EmptyState>Nothing logged yet.</EmptyState> : (
            <ul className="space-y-1 text-sm">
              {log.data.map((l) => (
                <li key={l.id} className="rounded-lg bg-black/40 px-3 py-2">
                  <span className="text-white/50">{dateTime(l.created_at)}</span>, <b>{l.action.replace('_', ' ')}</b> {l.target_user && <>· {name(l.target_user)}</>} {l.details && <span className="text-white/60">· {l.details}</span>}
                </li>
              ))}
            </ul>
          )
        )}
      </div>
      <Footer />
    </div>
  );
}
