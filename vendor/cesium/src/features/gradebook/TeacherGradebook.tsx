import { useMemo, useState } from 'react';
import { Link } from 'react-router';
import { useQueryClient } from '@tanstack/react-query';
import clsx from 'clsx';
import { supabase } from '@/lib/supabase';
import { useRoster, type RosterEntry } from '@/lib/queries';
import { cellFor, computeStudent, currentPeriod, gradeColor, inPeriod, letterFor, type GPeriod } from '@/lib/grading';
import { friendlyError } from '@/lib/errors';
import { pct, shortDate } from '@/lib/format';
import { toast } from '@/components/toast';
import { Modal } from '@/components/Modal';
import { PageLoader } from '@/components/Spinner';
import { EmptyState, ErrorState } from '@/components/EmptyState';
import { Avatar } from '@/features/avatar/Avatar';
import { lookFromProfile, type Assignment, type Grade } from '@/lib/types';
import { modeInfo } from '@/games/catalog';
import { gCats, gGrades, toG, useGradebookData } from './data';
import { MessageSquare, Pencil } from 'lucide-react';

const STATUS_ABBR: Record<string, string> = { missing: 'M', late: 'L', excused: 'EX', incomplete: 'INC' };

export function TeacherGradebook({ classId }: { classId: string }) {
  const roster = useRoster(classId);
  const data = useGradebookData(classId);
  const qc = useQueryClient();
  const [periodId, setPeriodId] = useState<string | 'all' | null>(null);
  const [catFilter, setCatFilter] = useState<string>('all');
  const [editing, setEditing] = useState<{ a: Assignment; s: RosterEntry; g?: Grade } | null>(null);
  const [detail, setDetail] = useState<RosterEntry | null>(null);
  const now = Date.now();

  const periods = (data.data?.periods ?? []) as GPeriod[];
  const activePeriod: GPeriod | null =
    periodId === 'all' ? null : periodId ? periods.find((p) => p.id === periodId) ?? null : currentPeriod(periods, now);

  const assignments = useMemo(
    () => (data.data?.assignments ?? []).filter((a) => inPeriod(toG(a), activePeriod) && (catFilter === 'all' || (a.category_id ?? 'none') === catFilter)),
    [data.data, activePeriod, catFilter],
  );
  const gradeMap = useMemo(() => {
    const m = new Map<string, Grade>();
    data.data?.grades.forEach((g) => m.set(`${g.assignment_id}:${g.student_id}`, g));
    return m;
  }, [data.data]);
  const catName = new Map(data.data?.categories.map((c) => [c.id, c.name]));

  const results = useMemo(() => {
    if (!data.data || !roster.data) return new Map<string, ReturnType<typeof computeStudent>>();
    const m = new Map<string, ReturnType<typeof computeStudent>>();
    for (const s of roster.data) {
      m.set(s.id, computeStudent(s.id, data.data.assignments.map(toG), gCats(data.data.categories), gGrades(data.data.grades), activePeriod, now));
    }
    return m;
  }, [data.data, roster.data, activePeriod, now]);

  if (roster.isLoading || data.isLoading) return <PageLoader />;
  if (roster.error || data.error) return <ErrorState error={friendlyError(roster.error ?? data.error)} />;
  const students = roster.data!;

  function exportCsv() {
    const header = ['Student', 'Overall %', 'Letter', ...assignments.map((a) => `${a.title} (${Number(a.points_possible)})`)];
    const lines = students.map((s) => {
      const r = results.get(s.id)!;
      return [
        s.display_name, r.percent ?? '', r.letter,
        ...assignments.map((a) => {
          const c = cellFor(toG(a), gradeMap.get(`${a.id}:${s.id}`) ? gGrades([gradeMap.get(`${a.id}:${s.id}`)!])[0] : undefined, now);
          return c.state === 'excused' ? 'EX' : c.points === null ? '' : c.state === 'missing' ? `${c.points} (M)` : String(c.points);
        }),
      ];
    });
    const csv = [header, ...lines].map((row) => row.map((v) => `"${String(v).replace(/"/g, '""')}"`).join(',')).join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `gradebook-${activePeriod?.name ?? 'year'}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  }

  const classAvg = (() => {
    const vals = students.map((s) => results.get(s.id)?.percent).filter((v): v is number => v !== null && v !== undefined);
    return vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null;
  })();

  return (
    <div>
      <div className="flex flex-wrap items-center gap-3">
        <select className="field w-auto" value={periodId ?? activePeriod?.id ?? 'all'} onChange={(e) => setPeriodId(e.target.value)} aria-label="Grading period">
          {periods.map((p) => <option key={p.id} value={p.id}>{p.name} ({shortDate(p.starts_on + 'T12:00:00')} – {shortDate(p.ends_on + 'T12:00:00')})</option>)}
          <option value="all">Whole year</option>
        </select>
        <select className="field w-auto" value={catFilter} onChange={(e) => setCatFilter(e.target.value)} aria-label="Category">
          <option value="all">All categories</option>
          {data.data!.categories.map((c) => <option key={c.id} value={c.id}>{c.name} ({Number(c.weight)}%)</option>)}
          <option value="none">Uncategorized</option>
        </select>
        <span className="text-white/70">Class average: <b style={{ color: gradeColor(classAvg) }}>{pct(classAvg)} {letterFor(classAvg)}</b></span>
        <div className="ml-auto flex gap-2">
          <Link to={`/classes/${classId}?tab=settings`} className="btn-ghost btn-sm">Categories & periods</Link>
          <button className="btn-ghost btn-sm" onClick={exportCsv}>Export CSV</button>
        </div>
      </div>

      {students.length === 0 ? (
        <EmptyState>No students yet.</EmptyState>
      ) : (
        <div className="mt-4 max-h-[calc(var(--app-h)*0.75)] overflow-auto rounded-xl border-2 border-white/15 bg-black/60 scrollbar-thin">
          <table className="border-separate border-spacing-0 text-sm">
            <thead>
              <tr>
                <th className="sticky left-0 top-0 z-30 min-w-[220px] border-b-2 border-r-2 border-white/15 bg-panel-2 px-3 py-2 text-left">Student</th>
                <th className="sticky top-0 z-20 min-w-[90px] border-b-2 border-r-2 border-white/15 bg-panel-2 px-2 py-2">{activePeriod?.name ?? 'Year'}</th>
                {assignments.map((a) => (
                  <th key={a.id} className="sticky top-0 z-20 min-w-[92px] max-w-[110px] border-b-2 border-r border-white/10 bg-panel-2 px-2 py-2 align-bottom font-normal">
                    <Link to={`/assignments/${a.id}`} className="block text-left hover:text-cs-soft" title={a.title}>
                      <span className="block text-[10px] text-white/50">{a.due_at ? shortDate(a.due_at) : '—'}, {modeInfo(a.mode).name}</span>
                      <span className="line-clamp-2 font-bold leading-tight">{a.title}</span>
                      <span className="block text-[10px] text-white/50">{catName.get(a.category_id ?? '') ?? 'Uncat.'}, {Number(a.points_possible)}</span>
                    </Link>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {students.map((s, i) => {
                const r = results.get(s.id)!;
                return (
                  <tr key={s.id} className={i % 2 ? 'bg-white/[0.02]' : ''}>
                    <th className="sticky left-0 z-10 border-b border-r-2 border-white/10 bg-panel px-3 py-1.5 text-left font-normal">
                      <button className="flex items-center gap-2 hover:text-cs-soft" onClick={() => setDetail(s)}>
                        <Avatar look={lookFromProfile(s)} size={26} />
                        <span className="truncate font-bold">{s.display_name}</span>
                        {r.missingCount > 0 && <span className="rounded-full bg-red-700 px-1.5 text-[10px] font-bold">{r.missingCount}M</span>}
                      </button>
                    </th>
                    <td className="border-b border-r-2 border-white/10 px-2 text-center font-bold" style={{ color: gradeColor(r.percent) }}>
                      {r.percent === null ? '—' : `${r.percent.toFixed(1)}`}<span className="ml-1 text-xs">{r.letter}</span>
                    </td>
                    {assignments.map((a) => {
                      const g = gradeMap.get(`${a.id}:${s.id}`);
                      const c = cellFor(toG(a), g ? gGrades([g])[0] : undefined, now);
                      return (
                        <td key={a.id} className="border-b border-r border-white/5 p-0">
                          <button
                            onClick={() => setEditing({ a, s, g })}
                            className={clsx(
                              'flex h-9 w-full items-center justify-center gap-1 px-1 tabular-nums transition hover:bg-cs/40',
                              c.state === 'missing' && 'bg-red-900/50 text-red-200',
                              c.state === 'excused' && 'text-white/40',
                              c.state === 'late' && 'bg-amber-900/40',
                            )}
                            title={g?.comment || undefined}
                            aria-label={`${s.display_name}, ${a.title}: ${c.points ?? 'no grade'}`}
                          >
                            {c.state === 'excused' ? 'EX' : c.points === null ? <span className="text-white/25">·</span> : c.points}
                            {g?.status && g.status !== 'excused' && <sup className="text-[9px] font-bold">{STATUS_ABBR[g.status]}</sup>}
                            {g?.is_override && <sup className="text-cs-soft"><Pencil size={9} aria-label="Override" className="inline" /></sup>}
                            {g?.comment && <sup><MessageSquare size={9} aria-label="Has comment" className="inline" /></sup>}
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
              <tr className="bg-panel-2">
                <th className="sticky left-0 z-10 border-r-2 border-white/15 bg-panel-2 px-3 py-2 text-left">Average</th>
                <td className="border-r-2 border-white/15 px-2 text-center font-bold">{pct(classAvg)}</td>
                {assignments.map((a) => {
                  const vals = students.map((s) => {
                    const g = gradeMap.get(`${a.id}:${s.id}`);
                    return cellFor(toG(a), g ? gGrades([g])[0] : undefined, now);
                  }).filter((c) => c.counts && c.percent !== null);
                  const avg = vals.length ? vals.reduce((t, c) => t + (c.percent ?? 0), 0) / vals.length : null;
                  return <td key={a.id} className="border-r border-white/10 px-2 text-center text-xs font-bold" style={{ color: gradeColor(avg) }}>{pct(avg, 0)}</td>;
                })}
              </tr>
            </tbody>
          </table>
        </div>
      )}
      <p className="mt-3 text-xs text-white/50">Click a cell to grade it. M = missing (counts as 0), L = late, EX = excused (doesn’t count), INC = incomplete, pencil = your override, speech bubble = comment. Missing work past its due date counts as 0 automatically.</p>

      {editing && (
        <GradeCellEditor
          {...editing}
          onClose={() => setEditing(null)}
          onSaved={() => { setEditing(null); void qc.invalidateQueries({ queryKey: ['gradebook', classId] }); }}
        />
      )}
      {detail && data.data && (
        <Modal open onClose={() => setDetail(null)} label="Student grades" className="max-w-xl">
          <div className="flex items-center gap-3 pr-8">
            <Avatar look={lookFromProfile(detail)} size={48} />
            <h2 className="text-2xl font-bold">{detail.display_name}</h2>
          </div>
          {(() => {
            const r = results.get(detail.id)!;
            return (
              <>
                <p className="mt-3 text-xl">{activePeriod?.name ?? 'Year'}: <b style={{ color: gradeColor(r.percent) }}>{pct(r.percent, 2)} {r.letter}</b></p>
                <table className="mt-4 w-full text-left">
                  <thead className="text-sm text-white/60"><tr><th>Category</th><th>Weight</th><th>Points</th><th>%</th></tr></thead>
                  <tbody>
                    {r.categories.map((c) => (
                      <tr key={c.id} className="border-t border-white/10">
                        <td className="py-1.5">{c.name}</td>
                        <td>{c.weight}%</td>
                        <td>{c.count ? `${+c.earned.toFixed(2)} / ${+c.possible.toFixed(2)}` : '—'}</td>
                        <td style={{ color: gradeColor(c.percent) }}>{pct(c.percent)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            );
          })()}
        </Modal>
      )}
    </div>
  );
}

function GradeCellEditor({ a, s, g, onClose, onSaved }: { a: Assignment; s: RosterEntry; g?: Grade; onClose: () => void; onSaved: () => void }) {
  const [points, setPoints] = useState(g?.points === null || g?.points === undefined ? '' : String(g.points));
  const [status, setStatus] = useState<string>(g?.status ?? '');
  const [comment, setComment] = useState(g?.comment ?? '');
  const [busy, setBusy] = useState(false);
  const max = Number(a.points_possible);

  async function save() {
    const p = points.trim() === '' ? null : Number(points);
    if (p !== null && (Number.isNaN(p) || p < 0 || p > 100000)) return toast('Enter a valid number of points.', 'error');
    setBusy(true);
    const row = {
      assignment_id: a.id, student_id: s.id, points: p,
      status: (status || null) as Grade['status'], comment: comment.trim(),
      // A typed score is the teacher's override; clearing it lets the student's best attempt fill it again.
      is_override: p !== null,
    };
    const { error } = await supabase.from('ce_grades').upsert(row, { onConflict: 'assignment_id,student_id' });
    setBusy(false);
    if (error) return toast(friendlyError(error), 'error');
    onSaved();
  }

  return (
    <Modal open onClose={onClose} label="Edit grade">
      <h2 className="pr-8 text-xl font-bold">{s.display_name}</h2>
      <p className="text-white/70">{a.title}, out of {max}</p>
      <div className="mt-4 grid gap-4">
        <div className="flex items-end gap-3">
          <div className="flex-1">
            <label className="label" htmlFor="gc-pts">Points</label>
            <input id="gc-pts" type="number" step="0.01" min={0} className="field text-2xl font-bold" value={points} onChange={(e) => setPoints(e.target.value)} data-autofocus onKeyDown={(e) => e.key === 'Enter' && save()} />
          </div>
          <span className="pb-3 text-xl text-white/60">/ {max}</span>
          {points !== '' && max > 0 && <span className="pb-3 text-xl font-bold" style={{ color: gradeColor((Number(points) / max) * 100) }}>{pct((Number(points) / max) * 100)}</span>}
        </div>
        <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Status">
          {[['', 'None'], ['missing', 'Missing'], ['late', 'Late'], ['excused', 'Excused'], ['incomplete', 'Incomplete']].map(([v, l]) => (
            <button key={v} role="radio" aria-checked={status === v} onClick={() => setStatus(v!)} className={clsx('btn btn-sm border-2', status === v ? 'border-cs-soft bg-cs/40' : 'border-white/20')}>{l}</button>
          ))}
        </div>
        <div>
          <label className="label" htmlFor="gc-com">Comment for the student</label>
          <textarea id="gc-com" className="field" rows={2} maxLength={500} value={comment} onChange={(e) => setComment(e.target.value)} />
        </div>
      </div>
      <div className="mt-6 flex flex-wrap justify-end gap-3">
        <button className="btn-ghost" onClick={onClose} disabled={busy}>Cancel</button>
        <button className="btn-primary" onClick={save} disabled={busy}>{busy ? 'Saving…' : 'Save'}</button>
      </div>
    </Modal>
  );
}
