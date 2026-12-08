import { useMemo, useState } from 'react';
import { Link } from 'react-router';
import clsx from 'clsx';
import { useMe } from '@/auth/AuthProvider';
import { cellFor, computeStudent, currentPeriod, gradeColor, inPeriod, rollup, type GPeriod } from '@/lib/grading';
import { friendlyError } from '@/lib/errors';
import { pct, shortDate } from '@/lib/format';
import { PageLoader } from '@/components/Spinner';
import { EmptyState, ErrorState } from '@/components/EmptyState';
import { gCats, gGrades, toG, useGradebookData } from './data';
import { MessageSquare } from 'lucide-react';
import { Ico, ModeIcon } from '@/components/icons';

const STATE_LABEL: Record<string, string> = { missing: 'Missing', late: 'Late', excused: 'Excused', incomplete: 'Incomplete', pending: 'Not graded yet', graded: '' };

/** One class, Skyward-style: term grades across the top, categories and assignments below. */
export function StudentClassGrades({ classId }: { classId: string }) {
  const me = useMe();
  const data = useGradebookData(classId, me.id);
  const [periodId, setPeriodId] = useState<string | null>(null);
  const now = Date.now();

  const periods = (data.data?.periods ?? []) as GPeriod[];
  const period = periodId === 'all' ? null : periodId ? periods.find((p) => p.id === periodId) ?? null : currentPeriod(periods, now);

  const summary = useMemo(() => {
    if (!data.data) return null;
    const args = [data.data.assignments.map(toG), gCats(data.data.categories), gGrades(data.data.grades)] as const;
    const byPeriod = periods.map((p) => computeStudent(me.id, ...args, p, now).percent);
    return { byPeriod, roll: rollup(byPeriod), current: computeStudent(me.id, ...args, period, now) };
  }, [data.data, periods, period, me.id, now]);

  if (data.isLoading) return <PageLoader />;
  if (data.error) return <ErrorState error={friendlyError(data.error)} />;
  const d = data.data!;
  const gradeOf = new Map(d.grades.map((g) => [g.assignment_id, g]));
  const shown = d.assignments.filter((a) => inPeriod(toG(a), period));

  return (
    <div className="flex flex-col gap-6">
      <div className="overflow-x-auto rounded-xl border-2 border-white/15">
        <table className="w-full min-w-[520px] text-center">
          <thead className="bg-panel-2 text-sm text-white/70">
            <tr>
              {periods.map((p) => <th key={p.id} className="px-3 py-2">{p.name}</th>)}
              <th className="px-3 py-2">S1</th><th className="px-3 py-2">S2</th><th className="px-3 py-2">Year</th>
            </tr>
          </thead>
          <tbody>
            <tr className="text-lg font-bold">
              {summary!.byPeriod.map((v, i) => (
                <td key={periods[i]!.id} className="px-3 py-3">
                  <button onClick={() => setPeriodId(periods[i]!.id)} className={clsx('rounded-lg px-2 py-1', period?.id === periods[i]!.id && 'bg-cs/40')} style={{ color: gradeColor(v) }}>{v === null ? '—' : v.toFixed(1)}</button>
                </td>
              ))}
              {[summary!.roll.s1, summary!.roll.s2, summary!.roll.year].map((v, i) => (
                <td key={i} className="px-3 py-3" style={{ color: gradeColor(v) }}>
                  {i === 2 ? <button onClick={() => setPeriodId('all')} className={clsx('rounded-lg px-2 py-1', periodId === 'all' && 'bg-cs/40')}>{v === null ? '—' : v.toFixed(1)}</button> : v === null ? '—' : v.toFixed(1)}
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>

      <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
        <div className="card p-5">
          <p className="text-sm text-white/60">{period?.name ?? 'Whole year'}</p>
          <p className="text-5xl font-bold" style={{ color: gradeColor(summary!.current.percent) }}>{pct(summary!.current.percent, 2)}</p>
          <p className="text-2xl font-bold">{summary!.current.letter}</p>
          {summary!.current.missingCount > 0 && <p className="mt-2 font-bold text-red-300">{summary!.current.missingCount} missing assignment{summary!.current.missingCount === 1 ? '' : 's'}</p>}
          <table className="mt-4 w-full text-left text-sm">
            <tbody>
              {summary!.current.categories.map((c) => (
                <tr key={c.id} className="border-t border-white/10">
                  <td className="py-1.5">{c.name} <span className="text-white/50">({c.weight}%)</span></td>
                  <td className="text-right font-bold" style={{ color: gradeColor(c.percent) }}>{pct(c.percent)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div>
          {shown.length === 0 ? (
            <EmptyState>No graded work in this period yet.</EmptyState>
          ) : (
            <ul className="divide-y divide-white/10 rounded-xl border-2 border-white/10 bg-black/40">
              {shown.map((a) => {
                const g = gradeOf.get(a.id);
                const c = cellFor(toG(a), g ? gGrades([g])[0] : undefined, now);
                return (
                  <li key={a.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
                    <ModeIcon mode={a.mode} size={24} className="text-white/80" />
                    <div className="min-w-0 flex-1">
                      <Link to={`/assignments/${a.id}`} className="font-bold hover:text-cs-soft">{a.title}</Link>
                      <p className="text-xs text-white/50">{d.categories.find((x) => x.id === a.category_id)?.name ?? 'Uncategorized'}{a.due_at && `, due ${shortDate(a.due_at)}`}</p>
                      {g?.comment && <p className="mt-1 text-sm text-cs-soft"><Ico icon={MessageSquare} size={14} className="mr-1" />{g.comment}</p>}
                    </div>
                    {STATE_LABEL[c.state] && <span className={clsx('rounded-full px-2 py-0.5 text-xs font-bold', c.state === 'missing' ? 'bg-red-700' : 'bg-white/10')}>{STATE_LABEL[c.state]}</span>}
                    <span className="w-28 text-right font-bold tabular-nums" style={{ color: gradeColor(c.percent) }}>
                      {c.state === 'excused' ? 'EX' : c.points === null ? '—' : `${c.points} / ${c.possible}`}
                    </span>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
