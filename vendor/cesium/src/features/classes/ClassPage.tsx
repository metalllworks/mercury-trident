import { lazy, Suspense, useEffect } from 'react';
import { Link, useParams, useSearchParams } from 'react-router';
import clsx from 'clsx';
import { useQueryClient } from '@tanstack/react-query';
import { useMe } from '@/auth/AuthProvider';
import { useClassFromList } from '@/lib/queries';
import { supabase } from '@/lib/supabase';
import { classTitle, ownClassTitle } from '@/lib/format';
import { ClassThumb } from '@/components/Thumbs';
import { PageLoader } from '@/components/Spinner';
import { ErrorState } from '@/components/EmptyState';
import { friendlyError } from '@/lib/errors';
import { toast } from '@/components/toast';
import { Footer } from '@/components/Layout';
import { ClassworkSection, ScheduledSection } from './Sections';
import { Stream } from './Stream';
import { PeopleTab } from './PeopleTab';
import { ClassworkList } from './ClassworkPage';

const ClassSettings = lazy(() => import('./ClassSettings').then((m) => ({ default: m.ClassSettings })));
const TeacherGradebook = lazy(() => import('@/features/gradebook/TeacherGradebook').then((m) => ({ default: m.TeacherGradebook })));
const StudentClassGrades = lazy(() => import('@/features/gradebook/StudentGrades').then((m) => ({ default: m.StudentClassGrades })));

const TABS = ['overview', 'classwork', 'people', 'grades', 'settings'] as const;
type Tab = (typeof TABS)[number];

export function ClassPage() {
  const { classId } = useParams();
  const me = useMe();
  const { cls, isLoading, error, refetch } = useClassFromList(classId);
  const [params, setParams] = useSearchParams();
  const qc = useQueryClient();
  const tab = (TABS.includes(params.get('tab') as Tab) ? params.get('tab') : 'overview') as Tab;
  const isTeacher = cls?.teacher_id === me.id;

  useEffect(() => {
    if (!classId || !cls) return;
    void supabase.rpc('ce_record_class_visit', { p_class: classId }).then(() => {
      void qc.invalidateQueries({ queryKey: ['my-classes'] });
    });
    // only on first open of this class
  }, [classId, cls?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (isLoading) return <PageLoader />;
  if (error) return <ErrorState error={friendlyError(error)} onRetry={() => refetch()} />;
  if (!cls) {
    return (
      <div className="py-20 text-center">
        <p className="text-2xl">This class doesn’t exist or you’re not in it.</p>
        <Link to="/classes" className="btn-primary mt-6">Back to your classes</Link>
      </div>
    );
  }

  const title = isTeacher ? ownClassTitle(cls.period) : classTitle(cls.teacher_name, cls.period);
  const tabs: { id: Tab; label: string }[] = [
    { id: 'overview', label: 'Overview' },
    { id: 'classwork', label: 'Classwork' },
    { id: 'people', label: 'People' },
    { id: 'grades', label: isTeacher ? 'Gradebook' : 'My Grades' },
    ...(isTeacher ? [{ id: 'settings' as Tab, label: 'Settings' }] : []),
  ];

  return (
    <div className="lg:flex lg:h-full lg:flex-col">
      <header className="relative -mx-4 -mt-6 shrink-0 sm:-mx-8 lg:-mx-11 lg:-mt-7">
        <ClassThumb color={cls.display_color} theme={cls.theme} name={cls.name} bannerUrl={cls.banner_url} big className="h-[240px] w-full items-start pt-10 sm:h-[300px] sm:pt-14 lg:h-[200px] lg:pt-6" />
        <h1 className="absolute bottom-2 left-4 right-4 text-3xl font-bold leading-none sm:left-8 sm:text-5xl lg:left-11 lg:text-[52px]">{title}</h1>
        {isTeacher && (
          <div className="absolute right-3 top-3 flex flex-wrap items-center justify-end gap-2 sm:right-6 sm:top-5">
            <button
              className="rounded-xl bg-black/60 px-3 py-1.5 text-lg font-bold hover:bg-black/80"
              onClick={() => { void navigator.clipboard?.writeText(cls.code); toast(`Copied class code ${cls.code}`, 'success'); }}
              title="Copy class code"
            >
              CODE: {cls.code}
            </button>
            <Link to={`/make?class=${cls.id}`} className="btn-primary btn-sm">+ New Activity</Link>
          </div>
        )}
      </header>

      <nav className="mt-3 flex shrink-0 gap-1 overflow-x-auto border-b-2 border-white/10 scrollbar-thin" aria-label="Class sections">
        {tabs.map((t) => (
          <button
            key={t.id}
            onClick={() => setParams(t.id === 'overview' ? {} : { tab: t.id }, { replace: true })}
            className={clsx(
              'shrink-0 border-b-2 px-4 py-2.5 text-lg font-bold transition',
              tab === t.id ? 'border-cs-soft text-white' : 'border-transparent text-white/60 hover:text-white',
            )}
            aria-current={tab === t.id ? 'page' : undefined}
          >
            {t.label}
          </button>
        ))}
      </nav>

      <div className={clsx('mt-6 lg:min-h-0 lg:flex-1', tab === 'overview' ? 'lg:overflow-hidden' : 'lg:overflow-y-auto lg:pr-2 scrollbar-thin')}>
        {tab === 'overview' && (
          <div className="lg:grid lg:h-full lg:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] lg:gap-10">
            <div className="flex min-w-0 flex-col gap-6 lg:overflow-hidden">
              <ScheduledSection classId={cls.id} />
              <div className="dotted-h" aria-hidden />
              <ClassworkSection classId={cls.id} />
            </div>
            <div className="dotted-v hidden lg:block" aria-hidden />
            <div className="dotted-h my-8 lg:hidden" aria-hidden />
            <Stream cls={cls} />
          </div>
        )}
        {tab === 'classwork' && <ClassworkList classId={cls.id} />}
        {tab === 'people' && <PeopleTab cls={cls} />}
        <Suspense fallback={<PageLoader />}>
          {tab === 'grades' && (isTeacher ? <TeacherGradebook classId={cls.id} /> : <StudentClassGrades classId={cls.id} />)}
          {tab === 'settings' && isTeacher && <ClassSettings cls={cls} />}
        </Suspense>
      </div>
      <Footer />
    </div>
  );
}
