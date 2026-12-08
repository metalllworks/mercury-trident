import { useMemo, useState } from 'react';
import { Link } from 'react-router';
import { useAuth } from '@/auth/AuthProvider';
import { useAssignments, useMyClasses } from '@/lib/queries';
import { classTitle, ownClassTitle } from '@/lib/format';
import { shade } from '@/lib/colors';
import { ActivityThumb, ClassThumb } from '@/components/Thumbs';
import { PageLoader } from '@/components/Spinner';
import { EmptyState, ErrorState } from '@/components/EmptyState';
import { friendlyError } from '@/lib/errors';
import { CreateClassModal, JoinClassModal } from './AddClassModals';
import { Footer } from '@/components/Layout';

export function ClassListPage() {
  const { isTeacher } = useAuth();
  const classes = useMyClasses();
  const ids = useMemo(() => classes.data?.map((c) => c.id), [classes.data]);
  const assignments = useAssignments(ids);
  const [adding, setAdding] = useState(false);

  if (classes.isLoading) return <PageLoader />;
  if (classes.error) return <ErrorState error={friendlyError(classes.error)} onRetry={() => classes.refetch()} />;

  const now = Date.now();
  return (
    <div className="-mx-4 -mt-6 sm:-mx-8 lg:-mx-11 lg:-mt-7">
      <h1 className="sr-only">Class List</h1>
      {classes.data!.length === 0 && (
        <EmptyState className="min-h-[calc(var(--app-h)*0.5)] flex-col gap-4">
          <span>{isTeacher ? 'You have no classes yet.' : 'You are not in any classes yet.'}</span>
          <button className="btn-primary" onClick={() => setAdding(true)}>{isTeacher ? 'Create a class' : 'Join a class'}</button>
        </EmptyState>
      )}
      {classes.data!.map((c) => {
        const work = (assignments.data ?? [])
          .filter((a) => a.class_id === c.id && a.play_type !== 'live' && (!a.open_at || new Date(a.open_at).getTime() <= now))
          .slice(0, 4);
        return (
          <section
            key={c.id}
            className="relative min-h-[300px] overflow-hidden border-b-[6px] border-black sm:min-h-[324px]"
            style={{ background: shade(c.display_color, -20) }}
          >
            <Link to={`/classes/${c.id}`} className="absolute inset-0" aria-label={`Open ${c.name}`} />
            <div className="pointer-events-none absolute inset-y-0 left-0 hidden w-[40%] opacity-40 md:block">
              <ClassThumb color={c.display_color} theme={c.theme} name="" showName={false} bannerUrl={c.banner_url} className="h-full w-full" />
            </div>
            <div className="pointer-events-none relative flex flex-col gap-4 p-4 sm:p-6 md:flex-row md:items-start md:justify-end">
              <div className="pointer-events-auto flex gap-3 overflow-x-auto pb-1 scrollbar-thin md:gap-9">
                {work.length === 0 && (
                  <p className="pointer-events-none py-16 pr-6 text-lg text-white/70">{isTeacher ? 'PLEASE assign something.' : 'Nothing’s here. Lucky you!'}</p>
                )}
                {work.map((a) => (
                  <Link key={a.id} to={`/assignments/${a.id}`} className="relative z-10 w-[130px] shrink-0 sm:w-[200px] md:w-[241px]" title={a.title}>
                    <ActivityThumb mode={a.mode} label={a.title} className="aspect-square w-full transition hover:brightness-110" />
                  </Link>
                ))}
              </div>
            </div>
            <div className="pointer-events-none relative px-4 pb-5 sm:px-8 lg:px-11">
              <h2 className="text-3xl font-bold leading-tight sm:text-5xl lg:text-[56px]">
                {isTeacher ? ownClassTitle(c.period) : classTitle(c.teacher_name, c.period)}
              </h2>
              <p className="text-lg text-white/85">{c.name}{c.is_weighted ? ', AP/DC' : ''}</p>
            </div>
          </section>
        );
      })}
      {classes.data!.length > 0 && (
        <div className="px-4 py-8 sm:px-8 lg:px-11">
          <button className="btn-ghost" onClick={() => setAdding(true)}>+ {isTeacher ? 'Create a class' : 'Join a class'}</button>
          <Footer />
        </div>
      )}
      {isTeacher ? <CreateClassModal open={adding} onClose={() => setAdding(false)} /> : <JoinClassModal open={adding} onClose={() => setAdding(false)} />}
    </div>
  );
}
