import { useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import clsx from 'clsx';
import { useAuth } from '@/auth/AuthProvider';
import { useMyClasses } from '@/lib/queries';
import { dateTime } from '@/lib/format';
import { friendlyError } from '@/lib/errors';
import { modeInfo, PLAY_TYPE_LABEL } from '@/games/catalog';
import { ActivityThumb } from '@/components/Thumbs';
import { PageLoader } from '@/components/Spinner';
import { EmptyState, ErrorState } from '@/components/EmptyState';
import { Footer } from '@/components/Layout';
import type { PlayType } from '@/lib/types';
import { useClasswork, useScheduled } from './useSchedule';
import { emptyText } from './Sections';

const STATUS_STYLE: Record<string, { label: string; cls: string }> = {
  todo: { label: 'To do', cls: 'bg-cs/60' },
  in_progress: { label: 'In progress', cls: 'bg-blue-600/70' },
  missing: { label: 'Missing', cls: 'bg-red-600' },
  done: { label: 'Done', cls: 'bg-green-600/80' },
  late: { label: 'Turned in late', cls: 'bg-amber-600/80' },
  locked: { label: 'Not open yet', cls: 'bg-white/20' },
  closed: { label: 'Closed', cls: 'bg-white/20' },
};

export function ClassworkList({ classId }: { classId?: string }) {
  const { isTeacher } = useAuth();
  const [filter, setFilter] = useState<'all' | 'todo' | 'done'>('all');
  const { rows, isLoading, error } = useClasswork(classId, { includeDone: true });

  const shown = useMemo(() => {
    if (!rows) return [];
    if (isTeacher || filter === 'all') return rows;
    if (filter === 'todo') return rows.filter((r) => ['todo', 'in_progress', 'missing'].includes(r.status ?? ''));
    return rows.filter((r) => ['done', 'late'].includes(r.status ?? ''));
  }, [rows, filter, isTeacher]);

  if (isLoading) return <PageLoader />;
  if (error) return <ErrorState error={friendlyError(error)} />;

  return (
    <div>
      {!isTeacher && (
        <div className="mb-5 flex gap-2" role="tablist">
          {(['all', 'todo', 'done'] as const).map((f) => (
            <button key={f} role="tab" aria-selected={filter === f} onClick={() => setFilter(f)} className={clsx('btn btn-sm border-2', filter === f ? 'border-cs-soft bg-cs/40' : 'border-white/20')}>
              {f === 'all' ? 'All' : f === 'todo' ? 'To do' : 'Done'}
            </button>
          ))}
        </div>
      )}
      {isTeacher && classId && (
        <div className="mb-5"><Link to={`/make?class=${classId}`} className="btn-primary">+ Assign something</Link></div>
      )}
      {shown.length === 0 ? (
        <EmptyState>{emptyText(isTeacher)}</EmptyState>
      ) : (
        <ul className="flex flex-col gap-3">
          {shown.map((r) => {
            const m = modeInfo(r.mode);
            const st = r.status ? STATUS_STYLE[r.status] : null;
            return (
              <li key={r.key}>
                <Link to={r.href} className="flex items-center gap-4 rounded-xl border-2 border-white/10 bg-black/50 p-3 transition hover:border-cs-soft hover:bg-cs/10">
                  <ActivityThumb mode={r.mode} label="" className="h-16 w-16 shrink-0 rounded-xl [&>span:last-child]:hidden" />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-lg font-bold">{r.title}</p>
                    <p className="truncate text-sm text-white/60">
                      {PLAY_TYPE_LABEL[r.playType as PlayType]}, {m.name}
                      {r.subtitle && `, ${r.subtitle}`}
                    </p>
                  </div>
                  <div className="hidden text-right text-sm sm:block">
                    {r.due ? <span className="text-white/70">Due {dateTime(r.due)}</span> : <span className="text-white/40">No due date</span>}
                  </div>
                  {st && <span className={clsx('shrink-0 rounded-full px-3 py-1 text-xs font-bold', st.cls)}>{st.label}</span>}
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

function ClassFilter() {
  const classes = useMyClasses();
  const [params, setParams] = useSearchParams();
  const value = params.get('class') ?? '';
  return (
    <select
      className="field w-auto"
      value={value}
      onChange={(e) => setParams(e.target.value ? { class: e.target.value } : {}, { replace: true })}
      aria-label="Filter by class"
    >
      <option value="">All classes</option>
      {classes.data?.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.period})</option>)}
    </select>
  );
}

export function ClassworkPage() {
  const [params] = useSearchParams();
  const classId = params.get('class') ?? undefined;
  return (
    <div>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-4xl font-bold sm:text-5xl">Classwork</h1>
        <ClassFilter />
      </div>
      <ClassworkList classId={classId} />
      <Footer />
    </div>
  );
}

export function ScheduledPage() {
  const [params] = useSearchParams();
  const classId = params.get('class') ?? undefined;
  const { isTeacher } = useAuth();
  const { items, isLoading, error } = useScheduled(classId);

  return (
    <div>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-4xl font-bold sm:text-5xl">Scheduled</h1>
        <ClassFilter />
      </div>
      {isLoading ? (
        <PageLoader />
      ) : error ? (
        <ErrorState error={friendlyError(error)} />
      ) : !items?.length ? (
        <EmptyState>{emptyText(isTeacher)}</EmptyState>
      ) : (
        <div className="grid grid-cols-2 gap-6 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">
          {items.map((it) => (
            <Link key={it.key} to={it.href} className="group">
              <div className="relative">
                <ActivityThumb mode={it.mode} label={it.title} className="aspect-square w-full transition group-" />
                {it.status === 'live' && <span className="absolute left-2 top-2 rounded-full bg-red-600 px-2.5 py-0.5 text-xs font-bold">Live</span>}
              </div>
              <p className="mt-2 truncate text-lg font-bold">{it.title}</p>
              <p className="truncate text-sm text-white/60">
                {it.cls?.name}, {it.status === 'live' ? 'Happening now' : it.status === 'scheduled' ? `Live ${dateTime(it.when)}` : `Opens ${dateTime(it.when)}`}
              </p>
            </Link>
          ))}
        </div>
      )}
      <Footer />
    </div>
  );
}
