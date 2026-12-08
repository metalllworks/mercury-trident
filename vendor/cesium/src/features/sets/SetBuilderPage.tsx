import { useEffect, useMemo, useState } from 'react';
import { Link, useBlocker, useNavigate, useParams } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import clsx from 'clsx';
import { supabase } from '@/lib/supabase';
import { useMe } from '@/auth/AuthProvider';
import { friendlyError } from '@/lib/errors';
import { toast } from '@/components/toast';
import { PageLoader, Spinner } from '@/components/Spinner';
import { ErrorState } from '@/components/EmptyState';
import { ConfirmDialog, Modal } from '@/components/Modal';
import { CLASS_PALETTE } from '@/lib/colors';
import { CHOICE_COLORS } from '@/games/ui/common';
import { ArrowDown, ArrowUp, Check, Copy, ImagePlus, Timer, Trash2, X } from 'lucide-react';
import { Ico } from '@/components/icons';

export interface DraftQuestion {
  key: string;
  kind: 'mc' | 'tf' | 'typed';
  prompt: string;
  image_url: string;
  choices: string[];
  correct: number[];
  accepted: string[];
  time_limit: number;
  explanation: string;
}

const newKey = () => Math.random().toString(36).slice(2, 10);

export function blankQuestion(kind: DraftQuestion['kind'] = 'mc'): DraftQuestion {
  return {
    key: newKey(), kind, prompt: '', image_url: '',
    choices: kind === 'mc' ? ['', '', '', ''] : kind === 'tf' ? ['True', 'False'] : [],
    correct: kind === 'typed' ? [] : [0], accepted: kind === 'typed' ? [''] : [], time_limit: 20, explanation: '',
  };
}

/** Returns a list of human-readable problems (empty = valid). */
export function validate(qs: DraftQuestion[]): string[] {
  const errs: string[] = [];
  qs.forEach((q, i) => {
    const n = `Question ${i + 1}`;
    if (!q.prompt.trim()) errs.push(`${n} needs a question.`);
    if (q.prompt.length > 500) errs.push(`${n} is too long (500 characters max).`);
    if (q.kind === 'mc') {
      const filled = q.choices.filter((c) => c.trim());
      if (filled.length < 2) errs.push(`${n} needs at least 2 answer choices.`);
      if (q.choices.some((c) => !c.trim())) errs.push(`${n} has an empty answer choice.`);
      if (!q.correct.length) errs.push(`${n} needs a correct answer.`);
    }
    if (q.kind === 'tf' && q.correct.length !== 1) errs.push(`${n}: pick True or False.`);
    if (q.kind === 'typed' && !q.accepted.some((a) => a.trim())) errs.push(`${n} needs at least one accepted answer.`);
  });
  return errs;
}

/**
 * Bulk import. One question per line, fields separated by | or tabs:
 *   Question | correct answer | wrong | wrong | wrong      → multiple choice (correct listed first; choices shuffled)
 *   Question | true   or   Question | false                 → true/false
 *   Question | =answer | =another accepted answer           → typed answer
 */
export function parseBulk(text: string): DraftQuestion[] {
  const out: DraftQuestion[] = [];
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    const parts = line.split(/\t|\s*\|\s*/).map((p) => p.trim()).filter((p, i) => i === 0 || p !== '');
    const [prompt, ...rest] = parts;
    if (!prompt || rest.length === 0) continue;
    if (rest.every((r) => r.startsWith('='))) {
      out.push({ ...blankQuestion('typed'), prompt, accepted: rest.map((r) => r.slice(1).trim()).filter(Boolean) });
    } else if (rest.length === 1 && /^(true|false|t|f)$/i.test(rest[0]!)) {
      out.push({ ...blankQuestion('tf'), prompt, correct: [/^t/i.test(rest[0]!) ? 0 : 1] });
    } else {
      const choices = rest.slice(0, 6);
      const order = choices.map((_, i) => i).sort(() => Math.random() - 0.5);
      out.push({ ...blankQuestion('mc'), prompt, choices: order.map((i) => choices[i]!), correct: [order.indexOf(0)] });
    }
  }
  return out;
}

export function SetBuilderPage() {
  const { setId } = useParams();
  const isNew = setId === 'new';
  const me = useMe();
  const navigate = useNavigate();
  const qc = useQueryClient();

  const loaded = useQuery({
    queryKey: ['set-edit', setId],
    enabled: !isNew,
    queryFn: async () => {
      const s = await supabase.from('ce_question_sets').select('*').eq('id', setId!).maybeSingle();
      if (s.error) throw s.error;
      if (!s.data) return null;
      const [q, k] = await Promise.all([
        supabase.from('ce_questions').select('*').eq('set_id', setId!).order('position'),
        supabase.from('ce_question_keys').select('*').eq('set_id', setId!),
      ]);
      if (q.error) throw q.error;
      if (k.error) throw k.error;
      const keys = new Map(k.data.map((x) => [x.question_id, x]));
      const questions: DraftQuestion[] = q.data.map((x) => {
        const key = keys.get(x.id);
        return {
          key: x.id, kind: x.kind as DraftQuestion['kind'], prompt: x.prompt, image_url: x.image_url ?? '', choices: x.choices,
          correct: key?.correct_choices ?? [], accepted: key?.accepted_answers?.length ? key.accepted_answers : x.kind === 'typed' ? [''] : [],
          time_limit: x.time_limit, explanation: key?.explanation ?? '',
        };
      });
      return { set: s.data, questions };
    },
  });

  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [subject, setSubject] = useState('');
  const [color, setColor] = useState<string>(CLASS_PALETTE[0]);
  const [isPublic, setIsPublic] = useState(false);
  const [questions, setQuestions] = useState<DraftQuestion[]>(() => (isNew ? [blankQuestion()] : []));
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  const [importOpen, setImportOpen] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [initialized, setInitialized] = useState(isNew);

  useEffect(() => {
    if (initialized || !loaded.data) return;
    const { set, questions: qs } = loaded.data;
    setTitle(set.title);
    setDescription(set.description);
    setSubject(set.subject);
    setColor(set.color);
    setIsPublic(set.is_public);
    setQuestions(qs.length ? qs : [blankQuestion()]);
    setInitialized(true);
  }, [loaded.data, initialized]);

  const blocker = useBlocker(({ currentLocation, nextLocation }) => dirty && !saving && currentLocation.pathname !== nextLocation.pathname);
  useEffect(() => {
    if (!dirty) return;
    const h = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ''; };
    window.addEventListener('beforeunload', h);
    return () => window.removeEventListener('beforeunload', h);
  }, [dirty]);

  const owner = isNew || loaded.data?.set.owner_id === me.id;
  const update = (i: number, patch: Partial<DraftQuestion>) => {
    setQuestions((qs) => qs.map((q, j) => (j === i ? { ...q, ...patch } : q)));
    setDirty(true);
  };

  async function save(): Promise<string | null> {
    const errs = validate(questions);
    if (!title.trim()) errs.unshift('Give your set a title.');
    if (!questions.length) errs.unshift('Add at least one question.');
    setErrors(errs);
    if (errs.length) {
      toast(errs[0]!, 'error');
      return null;
    }
    setSaving(true);
    try {
      let id = setId!;
      const meta = { title: title.trim(), description: description.trim(), subject: subject.trim(), color, is_public: isPublic };
      if (isNew) {
        const { data, error } = await supabase.from('ce_question_sets').insert({ ...meta, owner_id: me.id }).select('id').single();
        if (error) throw error;
        id = data.id;
      } else {
        const { error } = await supabase.from('ce_question_sets').update(meta).eq('id', id);
        if (error) throw error;
      }
      const payload = questions.map((q) => ({
        kind: q.kind,
        prompt: q.prompt.trim(),
        image_url: q.image_url.trim() || null,
        choices: q.kind === 'typed' ? [] : q.kind === 'tf' ? ['True', 'False'] : q.choices.map((c) => c.trim()),
        time_limit: q.time_limit,
        correct_choices: q.kind === 'typed' ? [] : q.correct,
        accepted_answers: q.kind === 'typed' ? q.accepted.map((a) => a.trim()).filter(Boolean) : [],
        explanation: q.explanation.trim(),
      }));
      const { error } = await supabase.rpc('ce_save_set_questions', { p_set: id, p_questions: payload as never });
      if (error) throw error;
      setDirty(false);
      toast('Set saved', 'success');
      void qc.invalidateQueries({ queryKey: ['my-sets'] });
      void qc.invalidateQueries({ queryKey: ['set-edit', id] });
      if (isNew) navigate(`/sets/${id}`, { replace: true });
      return id;
    } catch (e) {
      toast(friendlyError(e), 'error');
      return null;
    } finally {
      setSaving(false);
    }
  }

  if (!isNew && loaded.isLoading) return <PageLoader />;
  if (loaded.error) return <ErrorState error={friendlyError(loaded.error)} />;
  if (!isNew && !loaded.data) return <ErrorState error="Set not found." />;
  if (!owner) {
    return (
      <div className="py-16 text-center">
        <p className="text-2xl">This set belongs to another teacher.</p>
        <button className="btn-primary mt-4" onClick={async () => {
          const { data, error } = await supabase.rpc('ce_copy_set', { p_set: setId! });
          if (error) return toast(friendlyError(error), 'error');
          navigate(`/sets/${data.id}`);
        }}>Copy to my library</button>
      </div>
    );
  }

  return (
    <div className="pb-24">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link to="/sets" className="nav-link text-white/70">← My sets</Link>
        <div className="flex flex-wrap gap-2">
          <button className="btn-ghost btn-sm" onClick={() => setImportOpen(true)}>Bulk import</button>
          {!isNew && <button className="btn-ghost btn-sm text-red-300" onClick={() => setConfirmDelete(true)}>Delete set</button>}
          {!isNew && <button className="btn-ghost btn-sm" onClick={async () => { const id = dirty ? await save() : setId!; if (id) navigate(`/make?set=${id}`); }}>Use this set</button>}
        </div>
      </div>

      <section className="card mt-4 p-5 sm:p-7">
        <div className="grid gap-4 lg:grid-cols-[1fr_260px]">
          <div className="grid gap-4">
            <div>
              <label className="label" htmlFor="set-title">Set title</label>
              <input id="set-title" className="field text-2xl font-bold" maxLength={80} value={title} onChange={(e) => { setTitle(e.target.value); setDirty(true); }} placeholder="e.g. Unit 3: Atoms & Elements" />
            </div>
            <div>
              <label className="label" htmlFor="set-desc">Description</label>
              <textarea id="set-desc" className="field" rows={2} maxLength={500} value={description} onChange={(e) => { setDescription(e.target.value); setDirty(true); }} />
            </div>
          </div>
          <div className="grid gap-4">
            <div>
              <label className="label" htmlFor="set-subj">Subject</label>
              <input id="set-subj" className="field" maxLength={40} value={subject} onChange={(e) => { setSubject(e.target.value); setDirty(true); }} placeholder="Chemistry" />
            </div>
            <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Set color">
              {CLASS_PALETTE.map((c) => (
                <button key={c} role="radio" aria-checked={color === c} aria-label={c} onClick={() => { setColor(c); setDirty(true); }} className={clsx('h-7 w-7 rounded-full border', color === c ? 'border-white' : 'border-transparent')} style={{ background: c }} />
              ))}
            </div>
            <label className="flex items-center gap-3 text-sm">
              <input type="checkbox" className="h-5 w-5 accent-[#e2361f]" checked={isPublic} onChange={(e) => { setIsPublic(e.target.checked); setDirty(true); }} />
              Share in the public library (other teachers can copy it)
            </label>
          </div>
        </div>
      </section>

      {errors.length > 0 && (
        <div role="alert" className="mt-4 rounded-xl border-2 border-red-400/60 bg-red-950/60 p-4 text-red-100">
          <p className="font-bold">Fix these before saving:</p>
          <ul className="mt-1 list-disc pl-5 text-sm">{errors.slice(0, 8).map((e) => <li key={e}>{e}</li>)}</ul>
        </div>
      )}

      <div className="mt-6 flex flex-col gap-5">
        {questions.map((q, i) => (
          <QuestionEditor
            key={q.key}
            q={q}
            index={i}
            total={questions.length}
            onChange={(p) => update(i, p)}
            onMove={(d) => { setQuestions((qs) => { const n = [...qs]; const [x] = n.splice(i, 1); n.splice(i + d, 0, x!); return n; }); setDirty(true); }}
            onDuplicate={() => { setQuestions((qs) => { const n = [...qs]; n.splice(i + 1, 0, { ...q, key: newKey() }); return n; }); setDirty(true); }}
            onDelete={() => { setQuestions((qs) => qs.filter((_, j) => j !== i)); setDirty(true); }}
          />
        ))}
      </div>

      <div className="mt-5 flex flex-wrap gap-2">
        <button className="btn-ghost" onClick={() => { setQuestions((qs) => [...qs, blankQuestion('mc')]); setDirty(true); }}>+ Multiple choice</button>
        <button className="btn-ghost" onClick={() => { setQuestions((qs) => [...qs, blankQuestion('tf')]); setDirty(true); }}>+ True / False</button>
        <button className="btn-ghost" onClick={() => { setQuestions((qs) => [...qs, blankQuestion('typed')]); setDirty(true); }}>+ Typed answer</button>
      </div>

      <div className="fixed inset-x-0 bottom-0 z-20 border-t-2 border-white/10 bg-black/90 px-4 py-3 lg:pl-[260px]">
        <div className="mx-auto flex max-w-5xl items-center justify-between gap-3">
          <span className="text-sm text-white/60">{questions.length} question{questions.length === 1 ? '' : 's'}{dirty ? ', unsaved changes' : ', saved'}</span>
          <button className="btn-primary px-8" onClick={() => void save()} disabled={saving}>{saving ? <><Spinner size={18} /> Saving…</> : 'Save set'}</button>
        </div>
      </div>

      <ImportDialog open={importOpen} onClose={() => setImportOpen(false)} onImport={(qs) => {
        setQuestions((cur) => [...cur.filter((x) => x.prompt.trim() || cur.length > 1), ...qs]);
        setDirty(true);
        toast(`Imported ${qs.length} question${qs.length === 1 ? '' : 's'}`, 'success');
      }} />
      <ConfirmDialog
        open={confirmDelete}
        title="Delete this set?"
        body="This can’t be undone. Sets used by an assignment can’t be deleted until that assignment is deleted."
        confirmLabel="Delete"
        danger
        onClose={() => setConfirmDelete(false)}
        onConfirm={async () => {
          const { error } = await supabase.from('ce_question_sets').delete().eq('id', setId!);
          setConfirmDelete(false);
          if (error) return toast(friendlyError(error), 'error');
          setDirty(false);
          void qc.invalidateQueries({ queryKey: ['my-sets'] });
          navigate('/sets');
        }}
      />
      <ConfirmDialog
        open={blocker.state === 'blocked'}
        title="Leave without saving?"
        body="Your changes to this set will be lost."
        confirmLabel="Leave"
        danger
        onClose={() => blocker.reset?.()}
        onConfirm={() => blocker.proceed?.()}
      />
    </div>
  );
}

function QuestionEditor({
  q, index, total, onChange, onMove, onDuplicate, onDelete,
}: {
  q: DraftQuestion; index: number; total: number; onChange: (p: Partial<DraftQuestion>) => void; onMove: (d: number) => void; onDuplicate: () => void; onDelete: () => void;
}) {
  const me = useMe();
  const [uploading, setUploading] = useState(false);

  async function upload(file: File) {
    if (file.size > 5 * 1024 * 1024) return toast('Images must be under 5 MB.', 'error');
    setUploading(true);
    const ext = (file.name.split('.').pop() ?? 'png').toLowerCase().replace(/[^a-z0-9]/g, '');
    const path = `${me.id}/${Date.now()}-${Math.random().toString(36).slice(2, 8)}.${ext}`;
    const { error } = await supabase.storage.from('ce-set-images').upload(path, file, { contentType: file.type });
    setUploading(false);
    if (error) return toast(friendlyError(error), 'error');
    onChange({ image_url: supabase.storage.from('ce-set-images').getPublicUrl(path).data.publicUrl });
  }

  function setKind(kind: DraftQuestion['kind']) {
    if (kind === q.kind) return;
    if (kind === 'mc') onChange({ kind, choices: q.kind === 'tf' ? ['True', 'False', '', ''] : ['', '', '', ''], correct: [0], accepted: [] });
    if (kind === 'tf') onChange({ kind, choices: ['True', 'False'], correct: [0], accepted: [] });
    if (kind === 'typed') onChange({ kind, choices: [], correct: [], accepted: q.kind === 'mc' ? [q.choices[q.correct[0] ?? 0] ?? ''] : [''] });
  }

  return (
    <article className="card p-4 sm:p-6" aria-label={`Question ${index + 1}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="rounded-full bg-cs px-3 py-1 font-bold">{index + 1}</span>
        <div className="flex rounded-xl border-2 border-white/15 p-0.5" role="radiogroup" aria-label="Question type">
          {(['mc', 'tf', 'typed'] as const).map((k) => (
            <button key={k} role="radio" aria-checked={q.kind === k} onClick={() => setKind(k)} className={clsx('rounded-lg px-3 py-1 text-sm font-bold', q.kind === k ? 'bg-cs text-white' : 'text-white/60 hover:text-white')}>
              {k === 'mc' ? 'Multiple choice' : k === 'tf' ? 'True / False' : 'Typed'}
            </button>
          ))}
        </div>
        <label className="ml-auto flex items-center gap-2 text-sm text-white/70">
          <Ico icon={Timer} />
          <select className="field w-auto py-1 text-sm" value={q.time_limit} onChange={(e) => onChange({ time_limit: Number(e.target.value) })} aria-label="Time limit for live games">
            {[5, 10, 15, 20, 30, 45, 60, 90, 120].map((s) => <option key={s} value={s}>{s}s</option>)}
          </select>
        </label>
        <div className="flex gap-1">
          <button className="rounded-lg px-2 py-1 hover:bg-white/10 disabled:opacity-30" onClick={() => onMove(-1)} disabled={index === 0} aria-label="Move up"><Ico icon={ArrowUp} /></button>
          <button className="rounded-lg px-2 py-1 hover:bg-white/10 disabled:opacity-30" onClick={() => onMove(1)} disabled={index === total - 1} aria-label="Move down"><Ico icon={ArrowDown} /></button>
          <button className="rounded-lg px-2 py-1 hover:bg-white/10" onClick={onDuplicate} aria-label="Duplicate"><Ico icon={Copy} /></button>
          <button className="rounded-lg px-2 py-1 text-red-300 hover:bg-red-950/50 disabled:opacity-30" onClick={onDelete} disabled={total === 1} aria-label="Delete question"><Ico icon={Trash2} /></button>
        </div>
      </div>

      <textarea className="field mt-4 text-xl" rows={2} maxLength={500} placeholder="Type your question…" value={q.prompt} onChange={(e) => onChange({ prompt: e.target.value })} aria-label="Question" />

      <div className="mt-3 flex flex-wrap items-center gap-3">
        {q.image_url ? (
          <div className="flex items-center gap-3">
            <img src={q.image_url} alt="" className="h-20 rounded-lg object-contain" />
            <button className="btn-ghost btn-sm" onClick={() => onChange({ image_url: '' })}>Remove image</button>
          </div>
        ) : (
          <label className="btn-ghost btn-sm cursor-pointer">
            {uploading ? <Spinner size={16} /> : <><Ico icon={ImagePlus} className="mr-1" />Add image</>}
            <input type="file" accept="image/png,image/jpeg,image/gif,image/webp" className="sr-only" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
          </label>
        )}
      </div>

      {q.kind === 'typed' ? (
        <div className="mt-4">
          <p className="label">Accepted answers <span className="font-normal text-white/50">(not case-sensitive; extra spaces and end punctuation are ignored)</span></p>
          <div className="flex flex-col gap-2">
            {q.accepted.map((a, i) => (
              <div key={i} className="flex gap-2">
                <input className="field" value={a} maxLength={200} onChange={(e) => onChange({ accepted: q.accepted.map((x, j) => (j === i ? e.target.value : x)) })} placeholder={i === 0 ? 'Correct answer' : 'Also accept…'} aria-label={`Accepted answer ${i + 1}`} />
                {q.accepted.length > 1 && <button className="px-2 text-white/50 hover:text-red-300" onClick={() => onChange({ accepted: q.accepted.filter((_, j) => j !== i) })} aria-label="Remove answer"><Ico icon={X} /></button>}
              </div>
            ))}
          </div>
          {q.accepted.length < 10 && <button className="btn-ghost btn-sm mt-2" onClick={() => onChange({ accepted: [...q.accepted, ''] })}>+ Another accepted answer</button>}
        </div>
      ) : (
        <div className="mt-4 grid gap-2 sm:grid-cols-2">
          {q.choices.map((c, i) => {
            const correct = q.correct.includes(i);
            return (
              <div key={i} className={clsx('flex items-center gap-2 rounded-xl border p-2 transition', correct ? 'border-green-400' : 'border-transparent')} style={{ background: `${CHOICE_COLORS[i % CHOICE_COLORS.length]}33` }}>
                <button
                  onClick={() => onChange({ correct: q.kind === 'tf' ? [i] : correct ? q.correct.filter((x) => x !== i) : [...q.correct, i].sort() })}
                  className={clsx('flex h-9 w-9 shrink-0 items-center justify-center rounded-full border-2 text-lg font-bold', correct ? 'border-green-400 bg-green-500 text-black' : 'border-white/40 text-transparent hover:text-white/40')}
                  aria-label={correct ? `Choice ${i + 1} is correct` : `Mark choice ${i + 1} correct`}
                  aria-pressed={correct}
                ><Check size={18} aria-hidden /></button>
                {q.kind === 'tf' ? (
                  <span className="flex-1 px-2 text-lg font-bold">{c}</span>
                ) : (
                  <input className="min-w-0 flex-1 bg-transparent px-2 py-1 text-lg focus:outline-none" value={c} maxLength={200} onChange={(e) => onChange({ choices: q.choices.map((x, j) => (j === i ? e.target.value : x)) })} placeholder={`Answer ${i + 1}`} aria-label={`Answer ${i + 1}`} />
                )}
                {q.kind === 'mc' && q.choices.length > 2 && (
                  <button className="px-1 text-white/50 hover:text-red-300" onClick={() => onChange({ choices: q.choices.filter((_, j) => j !== i), correct: q.correct.filter((x) => x !== i).map((x) => (x > i ? x - 1 : x)) })} aria-label="Remove choice"><Ico icon={X} /></button>
                )}
              </div>
            );
          })}
          {q.kind === 'mc' && q.choices.length < 6 && <button className="btn-ghost btn-sm justify-self-start" onClick={() => onChange({ choices: [...q.choices, ''] })}>+ Choice</button>}
        </div>
      )}
      <details className="mt-3">
        <summary className="cursor-pointer text-sm text-white/60">Explanation (shown after answering)</summary>
        <textarea className="field mt-2" rows={2} maxLength={500} value={q.explanation} onChange={(e) => onChange({ explanation: e.target.value })} />
      </details>
    </article>
  );
}

function ImportDialog({ open, onClose, onImport }: { open: boolean; onClose: () => void; onImport: (qs: DraftQuestion[]) => void }) {
  const [text, setText] = useState('');
  const parsed = useMemo(() => parseBulk(text), [text]);
  return (
    <Modal open={open} onClose={onClose} label="Bulk import" className="max-w-2xl">
      <h2 className="pr-8 text-2xl font-bold">Bulk import</h2>
      <p className="mt-2 text-sm text-white/70">One question per line. Separate parts with <code className="rounded bg-white/10 px-1">|</code> or paste from a spreadsheet (tabs).</p>
      <dl className="mt-3 grid gap-x-4 gap-y-1.5 text-sm text-white/70 sm:grid-cols-[auto_1fr]">
        <dt className="text-white">Multiple choice</dt><dd><code className="rounded bg-white/10 px-1">What is H₂O? | Water | Salt | Sugar | Air</code> (correct answer first)</dd>
        <dt className="text-white">True or false</dt><dd><code className="rounded bg-white/10 px-1">The sun is a star | true</code></dd>
        <dt className="text-white">Typed answer</dt><dd><code className="rounded bg-white/10 px-1">Capital of France? | =Paris</code></dd>
      </dl>
      <textarea className="field mt-4 font-mono text-sm" rows={10} value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste questions here…" aria-label="Questions to import" />
      <div className="mt-4 flex items-center justify-between">
        <span className="text-sm text-white/60">{parsed.length} question{parsed.length === 1 ? '' : 's'} found</span>
        <div className="flex gap-2">
          <button className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary" disabled={!parsed.length} onClick={() => { onImport(parsed); setText(''); onClose(); }}>Import</button>
        </div>
      </div>
    </Modal>
  );
}
