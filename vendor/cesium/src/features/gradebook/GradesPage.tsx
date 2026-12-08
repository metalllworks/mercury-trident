import { useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import { useQueries } from '@tanstack/react-query';
import clsx from 'clsx';
import { useMe } from '@/auth/AuthProvider';
import { useMyClasses } from '@/lib/queries';
import { supabase } from '@/lib/supabase';
import { computeStudent, currentPeriod, gpaPoints, gradeColor, letterFor, rollup, type GPeriod } from '@/lib/grading';
import { PageLoader } from '@/components/Spinner';
import { EmptyState } from '@/components/EmptyState';
import { Footer } from '@/components/Layout';
import { classTitle } from '@/lib/format';
import { gCats, gGrades, toG } from './data';
import { TeacherGradebook } from './TeacherGradebook';
import { StudentClassGrades } from './StudentGrades';
import type { Assignment, Grade, GradeCategory, GradingPeriod } from '@/lib/types';

export function GradesPage() {
  const me = useMe();
  const classes = useMyClasses();
  const [params, setParams] = useSearchParams();
  const selected = params.get('class');
  const isTeacher = me.role === 'teacher';

  if (classes.isLoading) return <PageLoader />;
  const list = classes.data ?? [];
  const current = list.find((c) => c.id === selected) ?? (isTeacher ? list[0] : null);

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-4xl font-bold sm:text-5xl">{isTeacher ? 'Gradebook' : 'Grades'}</h1>
        {list.length > 0 && (isTeacher || current) && (
          <select className="field w-auto" value={current?.id ?? ''} onChange={(e) => setParams(e.target.value ? { class: e.target.value } : {})} aria-label="Class">
            {!isTeacher && <option value="">All classes</option>}
            {list.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.period})</option>)}
          </select>
        )}
      </div>
      <div className="mt-6">
        {list.length === 0 ? (
          <EmptyState>{isTeacher ? 'Create a class to start a gradebook.' : 'Join a class to see grades here.'}</EmptyState>
        ) : isTeacher ? (
          <TeacherGradebook classId={current!.id} key={current!.id} />
        ) : current ? (
          <>
            <button className="nav-link mb-4 text-white/70" onClick={() => setParams({})}>← All classes</button>
            <h2 className="mb-4 text-2xl font-bold">{current.name}, {classTitle(current.teacher_name, current.period)}</h2>
            <StudentClassGrades classId={current.id} key={current.id} />
          </>
        ) : (
          <StudentOverview onPick={(id) => setParams({ class: id })} />
        )}
      </div>
      <Footer />
    </div>
  );
}

/** Skyward's "Gradebook" landing: every class with term grades, plus weighted & unweighted GPA. */
function StudentOverview({ onPick }: { onPick: (id: string) => void }) {
  const me = useMe();
  const classes = useMyClasses();
  const list = classes.data ?? [];
  const queries = useQueries({
    queries: list.map((c) => ({
      queryKey: ['gradebook', c.id, me.id],
      queryFn: async () => {
        const [a, cat, p] = await Promise.all([
          supabase.from('ce_assignments').select('*').eq('class_id', c.id).eq('status', 'published').eq('is_graded', true),
          supabase.from('ce_grade_categories').select('*').eq('class_id', c.id),
          supabase.from('ce_grading_periods').select('*').eq('class_id', c.id).order('position'),
        ]);
        if (a.error) throw a.error;
        if (cat.error) throw cat.error;
        if (p.error) throw p.error;
        const g = a.data.length ? await supabase.from('ce_grades').select('*').eq('student_id', me.id).in('assignment_id', a.data.map((x) => x.id)) : { data: [] as Grade[], error: null };
        if (g.error) throw g.error;
        return { assignments: a.data as Assignment[], categories: cat.data as GradeCategory[], periods: p.data as GradingPeriod[], grades: g.data as Grade[] };
      },
    })),
  });
  const [weighted, setWeighted] = useState(true);
  const now = Date.now();

  const rows = useMemo(() => list.map((c, i) => {
    const d = queries[i]?.data;
    if (!d) return { c, loading: true as const };
    const args = [d.assignments.map(toG), gCats(d.categories), gGrades(d.grades)] as const;
    const periods = d.periods as GPeriod[];
    const byPeriod = periods.map((p) => computeStudent(me.id, ...args, p, now).percent);
    const cur = currentPeriod(periods, now);
    const curPct = computeStudent(me.id, ...args, cur, now);
    return { c, loading: false as const, periods, byPeriod, roll: rollup(byPeriod), cur, curPct };
  }), [list, queries, me.id, now]);

  const gpa = (() => {
    const pts = rows.filter((r) => !r.loading).map((r) => (r.loading ? null : gpaPoints(r.curPct.percent, weighted && r.c.is_weighted))).filter((x): x is number => x !== null);
    return pts.length ? pts.reduce((a, b) => a + b, 0) / pts.length : null;
  })();

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-4">
        <div className="card px-5 py-3">
          <p className="text-sm text-white/60">Current GPA</p>
          <p className="text-4xl font-bold text-cs-soft">{gpa === null ? '—' : gpa.toFixed(2)}</p>
        </div>
        <div className="flex gap-2" role="radiogroup" aria-label="GPA type">
          {[true, false].map((w) => (
            <button key={String(w)} role="radio" aria-checked={weighted === w} onClick={() => setWeighted(w)} className={clsx('btn btn-sm border-2', weighted === w ? 'border-cs-soft bg-cs/40' : 'border-white/20')}>
              {w ? 'Weighted (AP/DC +1)' : 'Unweighted'}
            </button>
          ))}
        </div>
      </div>
      <div className="overflow-x-auto rounded-xl border-2 border-white/15">
        <table className="w-full min-w-[720px] text-center">
          <thead className="bg-panel-2 text-sm text-white/70">
            <tr>
              <th className="px-4 py-2 text-left">Class</th>
              <th className="px-2 py-2">Q1</th><th className="px-2 py-2">Q2</th><th className="px-2 py-2">S1</th>
              <th className="px-2 py-2">Q3</th><th className="px-2 py-2">Q4</th><th className="px-2 py-2">S2</th>
              <th className="px-2 py-2">Year</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.c.id} className="border-t border-white/10">
                <td className="px-4 py-3 text-left">
                  <button className="text-left hover:text-cs-soft" onClick={() => onPick(r.c.id)}>
                    <span className="mr-2 inline-block h-3 w-3 rounded-full" style={{ background: r.c.display_color }} />
                    <b>{r.c.name}</b>{r.c.is_weighted && <span className="ml-2 rounded bg-cs/50 px-1.5 text-xs">AP/DC</span>}
                    <span className="block text-xs text-white/50">{r.c.teacher_name}, Period {r.c.period}</span>
                  </button>
                </td>
                {r.loading ? (
                  <td colSpan={7} className="text-white/40">Loading…</td>
                ) : (
                  [r.byPeriod[0], r.byPeriod[1], r.roll.s1, r.byPeriod[2], r.byPeriod[3], r.roll.s2, r.roll.year].map((v, i) => (
                    <td key={i} className={clsx('px-2 py-3 font-bold tabular-nums', (i === 2 || i === 5 || i === 6) && 'bg-white/[0.03]')} style={{ color: gradeColor(v ?? null) }}>
                      {v === null || v === undefined ? '—' : <>{v.toFixed(0)}<span className="ml-1 text-xs">{letterFor(v)}</span></>}
                    </td>
                  ))
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-sm text-white/50">Click a class for category and assignment details. Grades update as soon as you finish an assignment. Questions about a grade? <Link to="/chat" className="nav-link">Message your teacher</Link>.</p>
    </div>
  );
}
