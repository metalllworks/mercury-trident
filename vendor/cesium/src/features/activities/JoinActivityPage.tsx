import { useMemo } from 'react';
import { Link } from 'react-router';
import clsx from 'clsx';
import { useLiveSessions, useMyClasses, useMyWork } from '@/lib/queries';
import { modeInfo, PLAY_TYPE_LABEL } from '@/games/catalog';
import { ActivityThumb } from '@/components/Thumbs';
import { PageLoader } from '@/components/Spinner';
import { EmptyState } from '@/components/EmptyState';
import { Footer } from '@/components/Layout';
import { dateTime } from '@/lib/format';
import type { PlayType } from '@/lib/types';
import { ModeIcon } from '@/components/icons';

export function JoinActivityPage() {
  const classes = useMyClasses();
  const ids = useMemo(() => classes.data?.map((c) => c.id), [classes.data]);
  const live = useLiveSessions(ids);
  const work = useMyWork();
  const byClass = new Map(classes.data?.map((c) => [c.id, c]));

  if (classes.isLoading || live.isLoading) return <PageLoader />;
  const active = live.data?.filter((s) => s.status === 'lobby' || s.status === 'running') ?? [];
  const scheduled = live.data?.filter((s) => s.status === 'scheduled') ?? [];
  const todo = work.items?.filter((w) => ['todo', 'in_progress', 'missing'].includes(w.status)) ?? [];

  return (
    <div>
      <h1 className="text-4xl font-bold sm:text-5xl">Join an Activity</h1>
      <p className="mt-2 text-lg text-white/70">No codes. When your teacher starts a live game in one of your classes, it shows up here (and pops up wherever you are).</p>

      <section className="mt-8">
        <h2 className="text-2xl font-bold"><span className="mr-2 inline-block h-2.5 w-2.5 rounded-full bg-red-500 align-middle" aria-hidden />Live now</h2>
        {active.length === 0 ? (
          <EmptyState className="min-h-24">No live games right now.</EmptyState>
        ) : (
          <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {active.map((s) => {
              const m = modeInfo(s.mode);
              const c = byClass.get(s.class_id);
              return (
                <Link key={s.id} to={`/play/live/${s.id}`} className="group overflow-hidden rounded-xl border border-white/20 bg-black/60 transition hover:border-white">
                  <ActivityThumb mode={s.mode} label={m.name} className="h-40 w-full" />
                  <div className="p-4">
                    <p className="text-xl font-bold">{s.title}</p>
                    <p className="text-white/70">{c?.teacher_name}, {c?.name} ({c?.period})</p>
                    <span className="btn-good mt-3 w-full">{s.status === 'running' ? 'Jump in' : 'Join lobby'}</span>
                  </div>
                </Link>
              );
            })}
          </div>
        )}
      </section>

      {scheduled.length > 0 && (
        <section className="mt-10">
          <h2 className="text-2xl font-bold">Coming up</h2>
          <ul className="mt-3 space-y-2">
            {scheduled.map((s) => (
              <li key={s.id}>
                <Link to={`/play/live/${s.id}`} className="flex items-center gap-4 rounded-xl border-2 border-white/10 bg-black/50 p-3 hover:border-cs-soft">
                  <ModeIcon mode={s.mode} size={28} />
                  <span className="flex-1"><b>{s.title}</b><br /><span className="text-sm text-white/60">{byClass.get(s.class_id)?.name}, {dateTime(s.scheduled_for)}</span></span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="mt-10">
        <h2 className="text-2xl font-bold">Your assignments</h2>
        {todo.length === 0 ? (
          <EmptyState className="min-h-24">Nothing’s here. Lucky you!</EmptyState>
        ) : (
          <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {todo.map((w) => (
              <Link key={w.assignment.id} to={`/assignments/${w.assignment.id}`} className="group">
                <ActivityThumb mode={w.assignment.mode} label={w.assignment.title} className="aspect-square w-full rounded-xl transition group-" />
                <p className="mt-2 truncate font-bold">{w.assignment.title}</p>
                <p className={clsx('text-sm', w.status === 'missing' ? 'text-red-300' : 'text-white/60')}>
                  {PLAY_TYPE_LABEL[w.assignment.play_type as PlayType]}, {w.status === 'missing' ? 'Missing' : w.assignment.due_at ? `Due ${dateTime(w.assignment.due_at)}` : 'No due date'}
                </p>
              </Link>
            ))}
          </div>
        )}
      </section>
      <Footer />
    </div>
  );
}
