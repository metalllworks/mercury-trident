import { Link } from 'react-router';
import clsx from 'clsx';
import { ActivityThumb } from '@/components/Thumbs';
import { EmptyState, ErrorState } from '@/components/EmptyState';
import { Spinner } from '@/components/Spinner';
import { dateTime, shortDate } from '@/lib/format';
import { friendlyError } from '@/lib/errors';
import { useAuth } from '@/auth/AuthProvider';
import { useClasswork, useScheduled } from './useSchedule';

export function emptyText(isTeacher: boolean) {
  return isTeacher ? 'PLEASE assign something.' : 'Nothing’s here. Lucky you!';
}

/** "Scheduled" — two activity thumbnails and a See More arrow. */
export function ScheduledSection({ classId, max = 2 }: { classId?: string; max?: number }) {
  const { isTeacher } = useAuth();
  const { items, isLoading, error } = useScheduled(classId);
  const seeMore = classId ? `/scheduled?class=${classId}` : '/scheduled';

  return (
    <section aria-labelledby="sched-h" className="min-w-0">
      <h2 id="sched-h" className="text-[34px] font-bold sm:text-[38px]">Scheduled</h2>
      {isLoading ? (
        <div className="flex h-48 items-center justify-center"><Spinner /></div>
      ) : error ? (
        <ErrorState error={friendlyError(error)} />
      ) : !items?.length ? (
        <EmptyState className="min-h-48">{emptyText(isTeacher)}</EmptyState>
      ) : (
        <div className="mt-3 flex flex-wrap gap-5 sm:gap-8">
          {items.slice(0, max).map((it) => (
            <Link key={it.key} to={it.href} className="group w-[150px] sm:w-[180px]">
              <div className="relative">
                <ActivityThumb mode={it.mode} className="aspect-[212/195] w-full transition group- group-hover:brightness-110" label={it.title} />
                {it.status === 'live' && (
                  <span className="absolute left-2 top-2 rounded-full bg-red-600 px-2.5 py-0.5 text-xs font-bold">Live</span>
                )}
                {it.status !== 'live' && it.when && (
                  <span className="absolute left-2 top-2 rounded-full bg-black/70 px-2.5 py-0.5 text-xs font-bold">{shortDate(it.when)}</span>
                )}
              </div>
              <p className="mt-2 truncate text-xl sm:text-[22px]" title={it.title}>{it.title}</p>
              <p className="truncate text-sm text-white/60">
                {it.status === 'live' ? 'Happening now' : it.status === 'scheduled' ? `Live ${dateTime(it.when)}` : `Opens ${dateTime(it.when)}`}
              </p>
            </Link>
          ))}
          <Link to={seeMore} className="group w-[150px] sm:w-[160px]">
            <div className="tile-outline aspect-square w-full text-6xl font-light text-white/50 group-hover:text-white">-&gt;</div>
            <p className="mt-2 text-xl sm:text-[22px]">See More</p>
          </Link>
        </div>
      )}
    </section>
  );
}

const STATUS_LABEL: Record<string, string> = {
  todo: '', in_progress: 'IN PROGRESS', missing: 'MISSING', done: 'DONE', late: 'TURNED IN LATE', locked: 'LOCKED', closed: 'CLOSED',
};

/** "Classwork" — purple bars with "WORK NAME AND TEACHER NAME" and a See More bar. */
export function ClassworkSection({ classId, max = 2 }: { classId?: string; max?: number }) {
  const { isTeacher } = useAuth();
  const { rows, isLoading, error } = useClasswork(classId);
  const seeMore = classId ? `/classwork?class=${classId}` : '/classwork';

  return (
    <section aria-labelledby="cw-h" className="min-w-0">
      <h2 id="cw-h" className="text-[34px] font-bold sm:text-[38px]">Classwork</h2>
      {isLoading ? (
        <div className="flex h-48 items-center justify-center"><Spinner /></div>
      ) : error ? (
        <ErrorState error={friendlyError(error)} />
      ) : !rows?.length ? (
        <EmptyState className="min-h-48">{emptyText(isTeacher)}</EmptyState>
      ) : (
        <div className="mt-4 flex flex-col gap-4">
          {rows.slice(0, max).map((r) => (
            <Link key={r.key} to={r.href} className={clsx('purple-bar relative min-h-[50px] text-base sm:text-lg')}>
              <span className="truncate">{r.title} {r.subtitle && <span className="font-normal opacity-90">({r.subtitle})</span>}</span>
              {r.status && STATUS_LABEL[r.status] && (
                <span className={clsx('absolute right-3 rounded-full px-2 py-0.5 text-[11px] font-bold', r.status === 'missing' ? 'bg-red-600' : 'bg-black/40')}>
                  {STATUS_LABEL[r.status]}
                </span>
              )}
              {!r.status && r.due && <span className="absolute right-3 hidden text-xs font-bold opacity-80 sm:inline">DUE {shortDate(r.due)}</span>}
            </Link>
          ))}
          <Link to={seeMore} className="tile-outline min-h-[50px] text-lg text-white/60 hover:text-white">See More</Link>
        </div>
      )}
    </section>
  );
}

/** Two-column Scheduled | Classwork block with the dotted divider. */
export function ScheduleAndWork({ classId }: { classId?: string }) {
  return (
    <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_auto_minmax(0,1.1fr)]">
      <ScheduledSection classId={classId} />
      <div className="dotted-v hidden lg:block" aria-hidden />
      <div className="dotted-h lg:hidden" aria-hidden />
      <ClassworkSection classId={classId} />
    </div>
  );
}
