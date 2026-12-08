import { useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import clsx from 'clsx';
import { supabase } from '@/lib/supabase';
import { useMe } from '@/auth/AuthProvider';
import { useClassFromList, useRoster } from '@/lib/queries';
import { modeInfo, PLAY_TYPE_LABEL } from '@/games/catalog';
import { ActivityThumb } from '@/components/Thumbs';
import { PageLoader } from '@/components/Spinner';
import { EmptyState, ErrorState } from '@/components/EmptyState';
import { ConfirmDialog, Modal } from '@/components/Modal';
import { toast } from '@/components/toast';
import { Footer } from '@/components/Layout';
import { friendlyError } from '@/lib/errors';
import { dateTime, fromLocalInput, pct, periodLabel, toLocalInput } from '@/lib/format';
import { Avatar } from '@/features/avatar/Avatar';
import { lookFromProfile, type Assignment, type PlayType } from '@/lib/types';
import { Lock, MessageSquare, Pencil } from 'lucide-react';
import { Ico } from '@/components/icons';

export function AssignmentPage() {
  const { assignmentId } = useParams();
  const me = useMe();
  const q = useQuery({
    queryKey: ['assignment', assignmentId],
    queryFn: async () => {
      const { data, error } = await supabase.from('ce_assignments').select('*').eq('id', assignmentId!).maybeSingle();
      if (error) throw error;
      return data;
    },
  });
  const { cls } = useClassFromList(q.data?.class_id);

  if (q.isLoading) return <PageLoader />;
  if (q.error) return <ErrorState error={friendlyError(q.error)} onRetry={() => q.refetch()} />;
  if (!q.data) {
    return (
      <EmptyState className="flex-col gap-4">
        <span>This assignment doesn’t exist or isn’t available to you.</span>
        <Link to="/classwork" className="btn-primary">Back to classwork</Link>
      </EmptyState>
    );
  }
  const a = q.data;
  const m = modeInfo(a.mode);
  const isTeacher = cls?.teacher_id === me.id;

  return (
    <div>
      <div className="flex flex-col gap-6 md:flex-row">
        <ActivityThumb mode={a.mode} label={m.name} className="aspect-square w-full max-w-[260px] shrink-0 rounded-xl" />
        <div className="min-w-0 flex-1">
          {cls && <Link to={`/classes/${cls.id}`} className="nav-link text-white/70">{cls.name}, {periodLabel(cls.period)} period</Link>}
          <h1 className="mt-1 text-4xl font-bold sm:text-5xl">{a.title}</h1>
          <p className="mt-2 text-lg text-white/80">{m.name} ({PLAY_TYPE_LABEL[a.play_type as PlayType]}){a.status === 'draft' && ', draft'}</p>
          <dl className="mt-4 grid max-w-xl grid-cols-2 gap-y-2 text-white/85">
            <dt className="text-white/60">Opens</dt><dd>{a.open_at ? dateTime(a.open_at) : 'Now'}</dd>
            <dt className="text-white/60">Due</dt><dd>{a.due_at ? dateTime(a.due_at) : 'No due date'}</dd>
            {a.is_graded && <><dt className="text-white/60">Points</dt><dd>{Number(a.points_possible)}</dd></>}
            {a.max_attempts && <><dt className="text-white/60">Attempts</dt><dd>{a.max_attempts}</dd></>}
          </dl>
          {a.instructions && <p className="mt-4 max-w-2xl whitespace-pre-wrap rounded-xl bg-black/50 p-4">{a.instructions}</p>}
          <ul className="mt-4 max-w-2xl space-y-1 text-white/75">
            {m.howTo.map((h) => <li key={h}>• {h}</li>)}
          </ul>
        </div>
      </div>
      <div className="dotted-h my-8" />
      {isTeacher ? <TeacherAssignment a={a} /> : <StudentAssignment a={a} />}
      <Footer />
    </div>
  );
}

function StudentAssignment({ a }: { a: Assignment }) {
  const me = useMe();
  const navigate = useNavigate();
  const attempts = useQuery({
    queryKey: ['my-attempts-for', a.id],
    queryFn: async () => {
      const { data, error } = await supabase.from('ce_attempts').select('*').eq('assignment_id', a.id).eq('user_id', me.id).order('started_at', { ascending: false });
      if (error) throw error;
      return data;
    },
  });
  const grade = useQuery({
    queryKey: ['my-grade', a.id],
    queryFn: async () => {
      const { data, error } = await supabase.from('ce_grades').select('*').eq('assignment_id', a.id).eq('student_id', me.id).maybeSingle();
      if (error) throw error;
      return data;
    },
  });

  if (a.play_type === 'live') {
    return (
      <div className="flex flex-wrap items-center gap-4">
        {a.live_session_id && <Link className="btn-primary" to={`/play/live/${a.live_session_id}`}>Open live game</Link>}
        {grade.data && <p className="text-xl">Grade: <b>{grade.data.points ?? '—'}</b> / {Number(a.points_possible)}</p>}
      </div>
    );
  }

  const now = Date.now();
  const notOpen = !!a.open_at && new Date(a.open_at).getTime() > now;
  const pastDue = !!a.due_at && new Date(a.due_at).getTime() < now;
  const closed = pastDue && (a.settings as Record<string, unknown>)?.allow_late === false;
  const submitted = attempts.data?.filter((t) => t.status === 'submitted') ?? [];
  const inProgress = attempts.data?.find((t) => t.status === 'in_progress');
  const outOfTries = !!a.max_attempts && submitted.length >= a.max_attempts;
  const best = submitted.length ? Math.max(...submitted.map((t) => Number(t.percent ?? 0))) : null;

  return (
    <div className="grid gap-8 lg:grid-cols-[1fr_1fr]">
      <div className="flex flex-col items-start gap-4">
        {notOpen ? (
          <p className="rounded-xl bg-black/60 px-5 py-4 text-xl"><Ico icon={Lock} size={20} className="mr-2" />Opens {dateTime(a.open_at)}</p>
        ) : closed && !inProgress ? (
          <p className="rounded-xl bg-black/60 px-5 py-4 text-xl">This assignment is closed.</p>
        ) : outOfTries && !inProgress ? (
          <p className="rounded-xl bg-black/60 px-5 py-4 text-xl">You’ve used all {a.max_attempts} attempts.</p>
        ) : (
          <button className="btn-good px-10 py-4 text-2xl" onClick={() => navigate(`/play/assignment/${a.id}`)}>
            {inProgress ? 'Resume' : submitted.length ? 'Play again' : 'Play'}
          </button>
        )}
        {pastDue && !submitted.length && !closed && <p className="font-bold text-red-300">This is past due. Turn it in as soon as you can.</p>}
        {submitted.length > 0 && <p className="text-white/70">Replays can raise your grade (your best try counts) and earn a few bonus coins.</p>}
      </div>
      <div className="card p-5">
        <h2 className="text-2xl font-bold">Your results</h2>
        {grade.data && (
          <p className="mt-2 text-xl">
            Gradebook: <b className="text-cs-soft">{grade.data.points ?? '—'}</b> / {Number(a.points_possible)}
            {grade.data.status && <span className="ml-2 rounded-full bg-white/10 px-2 py-0.5 text-sm">{grade.data.status}</span>}
          </p>
        )}
        {grade.data?.comment && <p className="mt-2 rounded-xl bg-cs/20 p-3"><Ico icon={MessageSquare} className="mr-2" />{grade.data.comment}</p>}
        {best !== null && <p className="mt-2">Best try: <b>{pct(best)}</b></p>}
        {attempts.isLoading ? null : !attempts.data?.length ? (
          <p className="mt-3 text-white/60">Not started yet.</p>
        ) : (
          <ul className="mt-3 space-y-1 text-sm">
            {attempts.data.map((t) => (
              <li key={t.id} className="flex justify-between rounded-lg bg-black/40 px-3 py-2">
                <span>{dateTime(t.started_at)}</span>
                <span>{t.status === 'submitted' ? `${pct(Number(t.percent))}, ${t.correct_count}/${t.question_order.length}${t.is_late ? ', late' : ''}` : 'In progress'}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function TeacherAssignment({ a }: { a: Assignment }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const roster = useRoster(a.class_id);
  const data = useQuery({
    queryKey: ['assignment-submissions', a.id],
    queryFn: async () => {
      const [t, g, c] = await Promise.all([
        supabase.from('ce_attempts').select('user_id, status, percent, is_late, submitted_at, team_id').eq('assignment_id', a.id),
        supabase.from('ce_grades').select('*').eq('assignment_id', a.id),
        supabase.from('ce_grade_categories').select('id, name').eq('class_id', a.class_id).order('position'),
      ]);
      if (t.error) throw t.error;
      if (g.error) throw g.error;
      if (c.error) throw c.error;
      return { attempts: t.data, grades: g.data, categories: c.data };
    },
  });
  const [edit, setEdit] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const rows = useMemo(() => {
    if (!roster.data || !data.data) return [];
    return roster.data.map((s) => {
      const mine = data.data.attempts.filter((t) => t.user_id === s.id);
      const sub = mine.filter((t) => t.status === 'submitted');
      const best = sub.length ? Math.max(...sub.map((t) => Number(t.percent ?? 0))) : null;
      const grade = data.data.grades.find((g) => g.student_id === s.id);
      const pastDue = !!a.due_at && new Date(a.due_at).getTime() < Date.now();
      const status = sub.length ? (sub.every((t) => t.is_late) ? 'Late' : 'Done') : mine.length ? 'In progress' : pastDue ? 'Missing' : 'Not started';
      return { s, best, grade, status, tries: sub.length };
    });
  }, [roster.data, data.data, a.due_at]);

  const doneCount = rows.filter((r) => r.status === 'Done' || r.status === 'Late').length;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap gap-3">
        <button className="btn-ghost" onClick={() => setEdit(true)}>Edit</button>
        {a.play_type === 'live' && a.live_session_id && <Link className="btn-ghost" to={`/host/${a.live_session_id}`}>Live game</Link>}
        <Link className="btn-ghost" to={`/classes/${a.class_id}?tab=grades`}>Gradebook</Link>
        {a.set_id && <Link className="btn-ghost" to={`/sets/${a.set_id}`}>Question set</Link>}
        <button className="btn-ghost text-red-300" onClick={() => setConfirmDelete(true)}>Delete</button>
      </div>
      <section>
        <h2 className="text-2xl font-bold">Submissions <span className="text-white/50">({doneCount}/{rows.length})</span></h2>
        {roster.isLoading || data.isLoading ? <PageLoader /> : rows.length === 0 ? (
          <EmptyState>No students in this class yet.</EmptyState>
        ) : (
          <div className="mt-3 overflow-x-auto rounded-xl border-2 border-white/10">
            <table className="w-full min-w-[560px] text-left">
              <thead className="bg-white/5 text-sm text-white/60">
                <tr><th className="px-4 py-2">Student</th><th className="px-4 py-2">Status</th><th className="px-4 py-2">Best</th><th className="px-4 py-2">Tries</th><th className="px-4 py-2">Grade</th></tr>
              </thead>
              <tbody>
                {rows.map(({ s, best, grade, status, tries }) => (
                  <tr key={s.id} className="border-t border-white/5">
                    <td className="px-4 py-2"><span className="flex items-center gap-2"><Avatar look={lookFromProfile(s)} size={28} />{s.display_name}</span></td>
                    <td className="px-4 py-2"><span className={clsx('rounded-full px-2 py-0.5 text-xs font-bold', status === 'Missing' ? 'bg-red-700' : status === 'Done' ? 'bg-green-700' : status === 'Late' ? 'bg-amber-700' : 'bg-white/10')}>{status}</span></td>
                    <td className="px-4 py-2">{best === null ? '—' : pct(best)}</td>
                    <td className="px-4 py-2">{tries}</td>
                    <td className="px-4 py-2">{grade?.points ?? '—'} / {Number(a.points_possible)}{grade?.is_override && <Ico icon={Pencil} size={12} className="ml-1" aria-label="Override" />}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {edit && data.data && (
        <EditAssignment a={a} categories={data.data.categories} hasAttempts={data.data.attempts.length > 0} onClose={() => { setEdit(false); void qc.invalidateQueries({ queryKey: ['assignment', a.id] }); void qc.invalidateQueries({ queryKey: ['assignments'] }); }} />
      )}
      <ConfirmDialog
        open={confirmDelete}
        title="Delete this assignment?"
        body="All attempts and grades for it will be deleted. This can’t be undone."
        confirmLabel="Delete"
        danger
        onClose={() => setConfirmDelete(false)}
        onConfirm={async () => {
          const { error } = await supabase.from('ce_assignments').delete().eq('id', a.id);
          setConfirmDelete(false);
          if (error) return toast(friendlyError(error), 'error');
          void qc.invalidateQueries({ queryKey: ['assignments'] });
          navigate(`/classes/${a.class_id}?tab=classwork`);
        }}
      />
    </div>
  );
}

function EditAssignment({ a, categories, hasAttempts, onClose }: { a: Assignment; categories: { id: string; name: string }[]; hasAttempts: boolean; onClose: () => void }) {
  const [title, setTitle] = useState(a.title);
  const [instructions, setInstructions] = useState(a.instructions);
  const [openAt, setOpenAt] = useState(toLocalInput(a.open_at));
  const [dueAt, setDueAt] = useState(toLocalInput(a.due_at));
  const [points, setPoints] = useState(String(a.points_possible));
  const [category, setCategory] = useState(a.category_id ?? '');
  const [graded, setGraded] = useState(a.is_graded);
  const [maxAttempts, setMaxAttempts] = useState(a.max_attempts ? String(a.max_attempts) : '');
  const [status, setStatus] = useState(a.status);
  const settings = (a.settings ?? {}) as Record<string, unknown>;
  const [allowLate, setAllowLate] = useState(settings.allow_late !== false);
  const [showAnswers, setShowAnswers] = useState(settings.show_answers !== false);
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true);
    const { error } = await supabase.from('ce_assignments').update({
      title: title.trim(), instructions, open_at: fromLocalInput(openAt), due_at: fromLocalInput(dueAt),
      points_possible: Number(points) || 0, category_id: category || null, is_graded: graded,
      max_attempts: maxAttempts ? Number(maxAttempts) : null, status,
      settings: { ...settings, allow_late: allowLate, show_answers: showAnswers },
    }).eq('id', a.id);
    setBusy(false);
    if (error) return toast(friendlyError(error), 'error');
    toast('Saved', 'success');
    onClose();
  }

  return (
    <Modal open onClose={onClose} label="Edit assignment" className="max-w-xl">
        <h2 className="pr-8 text-2xl font-bold">Edit assignment</h2>
        <div className="mt-4 grid gap-4">
          <div><label className="label" htmlFor="ea-title">Title</label><input id="ea-title" className="field" value={title} maxLength={100} onChange={(e) => setTitle(e.target.value)} /></div>
          <div><label className="label" htmlFor="ea-ins">Instructions</label><textarea id="ea-ins" className="field" rows={3} maxLength={2000} value={instructions} onChange={(e) => setInstructions(e.target.value)} /></div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div><label className="label" htmlFor="ea-open">Opens</label><input id="ea-open" type="datetime-local" className="field" value={openAt} onChange={(e) => setOpenAt(e.target.value)} /></div>
            <div><label className="label" htmlFor="ea-due">Due</label><input id="ea-due" type="datetime-local" className="field" value={dueAt} onChange={(e) => setDueAt(e.target.value)} /></div>
          </div>
          <div className="grid gap-4 sm:grid-cols-3">
            <div><label className="label" htmlFor="ea-pts">Points</label><input id="ea-pts" type="number" min={0} className="field" value={points} onChange={(e) => setPoints(e.target.value)} /></div>
            <div className="sm:col-span-2"><label className="label" htmlFor="ea-cat">Category</label>
              <select id="ea-cat" className="field" value={category} onChange={(e) => setCategory(e.target.value)}>
                <option value="">Uncategorized</option>
                {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
            </div>
          </div>
          {a.play_type !== 'live' && (
            <div><label className="label" htmlFor="ea-max">Max attempts (blank = unlimited)</label><input id="ea-max" type="number" min={1} max={100} className="field" value={maxAttempts} onChange={(e) => setMaxAttempts(e.target.value)} /></div>
          )}
          <label className="flex items-center gap-3"><input type="checkbox" className="h-5 w-5 accent-[#e2361f]" checked={graded} onChange={(e) => setGraded(e.target.checked)} />Counts toward the grade</label>
          {a.play_type !== 'live' && <label className="flex items-center gap-3"><input type="checkbox" className="h-5 w-5 accent-[#e2361f]" checked={allowLate} onChange={(e) => setAllowLate(e.target.checked)} />Allow late work</label>}
          {a.play_type !== 'live' && <label className="flex items-center gap-3"><input type="checkbox" className="h-5 w-5 accent-[#e2361f]" checked={showAnswers} onChange={(e) => setShowAnswers(e.target.checked)} />Show correct answers after each question</label>}
          {a.play_type !== 'live' && (
            <label className="flex items-center gap-3"><input type="checkbox" className="h-5 w-5 accent-[#e2361f]" checked={status === 'draft'} disabled={hasAttempts} onChange={(e) => setStatus(e.target.checked ? 'draft' : 'published')} />Draft (hidden from students){hasAttempts && <span className="text-xs text-white/50">— students already started</span>}</label>
          )}
        </div>
        <div className="mt-6 flex justify-end gap-3">
          <button className="btn-ghost" onClick={onClose} disabled={busy}>Cancel</button>
          <button className="btn-primary" onClick={save} disabled={busy || !title.trim()}>{busy ? 'Saving…' : 'Save'}</button>
        </div>
    </Modal>
  );
}
