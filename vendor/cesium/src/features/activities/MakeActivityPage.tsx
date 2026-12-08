import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import clsx from 'clsx';
import { supabase } from '@/lib/supabase';
import { useMe } from '@/auth/AuthProvider';
import { useMyClasses } from '@/lib/queries';
import { LIVE_MODES, MODES, SOLO_MODES, TEAM_MODES, modeInfo, type ModeId } from '@/games/catalog';
import { ActivityThumb } from '@/components/Thumbs';
import { Modal } from '@/components/Modal';
import { PageLoader } from '@/components/Spinner';
import { toast } from '@/components/toast';
import { friendlyError } from '@/lib/errors';
import { fromLocalInput, periodLabel } from '@/lib/format';
import { Footer } from '@/components/Layout';
import { PublicLibrary, SetCard, useMySets } from '@/features/sets/SetsPage';
import type { PlayType } from '@/lib/types';
import { Check, Radio, Target, Users, type LucideIcon } from 'lucide-react';

const PLAY_TYPES: { id: PlayType; title: string; icon: LucideIcon; desc: string }[] = [
  { id: 'live', title: 'Live Play', icon: Radio, desc: 'The whole class period plays together right now. Everyone in the class is added for you, so there are no codes.' },
  { id: 'team', title: 'Team Play', icon: Users, desc: 'Students are auto-split into equal teams. Everyone plays on their own time; answers power their team.' },
  { id: 'solo', title: 'Solo Play', icon: Target, desc: 'A self-paced game assignment. Graded on each student’s first-try accuracy.' },
];

function Step({ n, title, children, done }: { n: number; title: string; children: React.ReactNode; done?: boolean }) {
  return (
    <section className="mt-10">
      <h2 className="flex items-center gap-3 text-2xl font-bold sm:text-3xl">
        <span className={clsx('flex h-9 w-9 items-center justify-center rounded-full text-lg', done ? 'bg-green-500 text-black' : 'bg-cs')}>{done ? <Check size={18} aria-hidden /> : n}</span>
        {title}
      </h2>
      <div className="mt-4">{children}</div>
    </section>
  );
}

export function MakeActivityPage() {
  const me = useMe();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [params] = useSearchParams();
  const classes = useMyClasses();
  const sets = useMySets();

  const [playType, setPlayType] = useState<PlayType | null>(null);
  const [mode, setMode] = useState<ModeId | null>(null);
  const [setId, setSetId] = useState<string | null>(params.get('set'));
  const [classIds, setClassIds] = useState<string[]>(params.get('class') ? [params.get('class')!] : []);
  const [libraryOpen, setLibraryOpen] = useState(false);

  const [title, setTitle] = useState('');
  const [instructions, setInstructions] = useState('');
  const [when, setWhen] = useState<'now' | 'later'>('now');
  const [openAt, setOpenAt] = useState('');
  const [dueAt, setDueAt] = useState('');
  const [graded, setGraded] = useState(true);
  const [points, setPoints] = useState('100');
  const [categoryName, setCategoryName] = useState('');
  const [maxAttempts, setMaxAttempts] = useState('');
  const [minutes, setMinutes] = useState(7);
  const [teamCount, setTeamCount] = useState(0);
  const [questionLimit, setQuestionLimit] = useState('');
  const [allowLate, setAllowLate] = useState(true);
  const [showAnswers, setShowAnswers] = useState(true);
  const [busy, setBusy] = useState(false);

  const modes = playType === 'live' ? LIVE_MODES : playType === 'team' ? TEAM_MODES : playType === 'solo' ? SOLO_MODES : [];
  const chosenSet = sets.data?.find((s) => s.id === setId);

  useEffect(() => {
    if (mode && playType && !MODES[mode].playTypes.includes(playType)) setMode(null);
    if (playType === 'live' && classIds.length > 1) setClassIds(classIds.slice(0, 1));
  }, [playType]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (mode) setMinutes(MODES[mode].defaultMinutes ?? 7);
  }, [mode]);

  useEffect(() => {
    if (chosenSet && !title) setTitle(chosenSet.title);
  }, [chosenSet]); // eslint-disable-line react-hooks/exhaustive-deps

  const categories = useQuery({
    queryKey: ['categories-for', classIds.join(',')],
    enabled: classIds.length > 0,
    queryFn: async () => {
      const { data, error } = await supabase.from('ce_grade_categories').select('id, class_id, name').in('class_id', classIds).order('position');
      if (error) throw error;
      return data;
    },
  });
  const categoryNames = useMemo(() => [...new Set(categories.data?.map((c) => c.name) ?? [])], [categories.data]);
  useEffect(() => {
    if (!categoryName && categoryNames.length) setCategoryName(playType === 'live' ? (categoryNames.find((n) => /practice/i.test(n)) ?? categoryNames[0]!) : (categoryNames.find((n) => /daily/i.test(n)) ?? categoryNames[0]!));
  }, [categoryNames]); // eslint-disable-line react-hooks/exhaustive-deps

  const ready = playType && mode && setId && classIds.length > 0 && title.trim() && (when === 'now' || openAt);

  async function create() {
    if (!ready || !playType || !mode || !setId) return;
    setBusy(true);
    try {
      if (playType === 'live') {
        const classId = classIds[0]!;
        const cat = categories.data?.find((c) => c.class_id === classId && c.name === categoryName);
        const { data, error } = await supabase.rpc('ce_create_live_session', {
          p_class: classId, p_set: setId, p_mode: mode, p_title: title.trim(),
          p_settings: { duration_minutes: minutes } as never,
          p_scheduled_for: when === 'later' ? fromLocalInput(openAt) ?? undefined : undefined,
          p_graded: graded, p_category: cat?.id ?? undefined, p_points: Number(points) || 100,
        });
        if (error) throw error;
        void qc.invalidateQueries({ queryKey: ['live-sessions'] });
        void qc.invalidateQueries({ queryKey: ['assignments'] });
        if (data.status === 'lobby') navigate(`/host/${data.id}`);
        else {
          toast('Live game scheduled', 'success');
          navigate(`/classes/${classId}`);
        }
        return;
      }
      const rows = classIds.map((cid) => ({
        class_id: cid,
        created_by: me.id,
        set_id: setId,
        title: title.trim(),
        instructions: instructions.trim(),
        play_type: playType,
        mode,
        category_id: categories.data?.find((c) => c.class_id === cid && c.name === categoryName)?.id ?? null,
        points_possible: Number(points) || 0,
        is_graded: graded,
        open_at: when === 'later' ? fromLocalInput(openAt) : null,
        due_at: fromLocalInput(dueAt),
        max_attempts: maxAttempts ? Number(maxAttempts) : null,
        settings: {
          allow_late: allowLate,
          show_answers: showAnswers,
          ...(questionLimit ? { question_limit: Number(questionLimit) } : {}),
          ...(playType === 'team' && teamCount > 0 ? { team_count: teamCount } : {}),
        },
      }));
      const { error } = await supabase.from('ce_assignments').insert(rows);
      if (error) throw error;
      toast(`Assigned to ${classIds.length} class${classIds.length === 1 ? '' : 'es'}!`, 'success');
      void qc.invalidateQueries({ queryKey: ['assignments'] });
      navigate(classIds.length === 1 ? `/classes/${classIds[0]}?tab=classwork` : '/classwork');
    } catch (e) {
      toast(friendlyError(e), 'error');
    } finally {
      setBusy(false);
    }
  }

  if (classes.isLoading || sets.isLoading) return <PageLoader />;
  if (!classes.data?.length) {
    return (
      <div className="py-16 text-center">
        <h1 className="text-4xl font-bold">Make an Activity</h1>
        <p className="mt-3 text-lg text-white/70">Create a class first, then you can assign games to it.</p>
        <Link to="/" className="btn-primary mt-6">Go create a class</Link>
      </div>
    );
  }

  return (
    <div className="pb-10">
      <h1 className="text-4xl font-bold sm:text-5xl">Make an Activity</h1>
      <p className="mt-2 text-lg text-white/70">Every activity is a game. Pick how your class plays, the game mode, and a question set.</p>

      <Step n={1} title="How will they play?" done={!!playType}>
        <div className="grid gap-4 md:grid-cols-3">
          {PLAY_TYPES.map((p) => (
            <button key={p.id} onClick={() => setPlayType(p.id)} className={clsx('flex flex-col items-start justify-start rounded-xl border p-5 text-left transition', playType === p.id ? 'border-cs-soft bg-cs/30' : 'border-white/15 bg-black/50 hover:border-white/50')} aria-pressed={playType === p.id}>
              <p.icon size={32} aria-hidden strokeWidth={1.75} />
              <p className="mt-2 text-2xl font-bold">{p.title}</p>
              <p className="mt-1 text-white/70">{p.desc}</p>
            </button>
          ))}
        </div>
      </Step>

      {playType && (
        <Step n={2} title="Pick a game mode" done={!!mode}>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {modes.map((id) => {
              const m = modeInfo(id);
              return (
                <button key={id} onClick={() => setMode(id)} className={clsx('flex flex-col overflow-hidden rounded-xl border text-left transition', mode === id ? 'border-white' : 'border-transparent')} aria-pressed={mode === id}>
                  <ActivityThumb mode={id} className="h-32 w-full" />
                  <div className="w-full flex-1 bg-black/70 p-3">
                    <p className="text-sm text-white/80">{m.tagline}</p>
                  </div>
                </button>
              );
            })}
          </div>
          {mode && (
            <ul className="mt-4 max-w-3xl space-y-1 rounded-xl bg-black/50 p-4 text-white/85">
              {modeInfo(mode).howTo.map((h) => <li key={h}>• {h}</li>)}
            </ul>
          )}
        </Step>
      )}

      {mode && (
        <Step n={3} title="Pick a question set" done={!!setId}>
          <div className="flex flex-wrap gap-2">
            <Link to="/sets/new" className="btn-primary btn-sm">+ Build a new set</Link>
            <button className="btn-ghost btn-sm" onClick={() => setLibraryOpen(true)}>Browse public library</button>
          </div>
          {!sets.data?.length ? (
            <p className="mt-4 text-white/60">You don’t have any sets yet.</p>
          ) : (
            <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {sets.data.map((s) => (
                <button key={s.id} onClick={() => s.question_count > 0 && setSetId(s.id)} disabled={s.question_count === 0} className={clsx('rounded-xl text-left ring-offset-2 ring-offset-black transition disabled:opacity-40', setId === s.id && 'ring-4 ring-white')} aria-pressed={setId === s.id}>
                  <SetCard set={s} />
                </button>
              ))}
            </div>
          )}
        </Step>
      )}

      {setId && (
        <Step n={4} title={playType === 'live' ? 'Which class period?' : 'Which classes?'} done={classIds.length > 0}>
          <div className="flex flex-wrap gap-3">
            {classes.data.map((c) => {
              const on = classIds.includes(c.id);
              return (
                <button
                  key={c.id}
                  onClick={() => setClassIds(playType === 'live' ? [c.id] : on ? classIds.filter((x) => x !== c.id) : [...classIds, c.id])}
                  className={clsx('flex items-center gap-3 rounded-xl border px-4 py-3 font-bold transition', on ? 'border-white bg-white/10' : 'border-white/15 hover:border-white/50')}
                  aria-pressed={on}
                >
                  <span className="h-5 w-5 rounded-md" style={{ background: c.display_color }} aria-hidden />
                  {c.name}, {periodLabel(c.period)} period
                </button>
              );
            })}
          </div>
          {playType !== 'live' && <p className="mt-2 text-sm text-white/50">Pick several periods to assign to all of them at once.</p>}
        </Step>
      )}

      {classIds.length > 0 && playType && mode && (
        <Step n={5} title="Details">
          <div className="card grid max-w-3xl gap-5 p-5 sm:p-7">
            <div>
              <label className="label" htmlFor="mk-title">Title</label>
              <input id="mk-title" className="field text-lg" value={title} maxLength={100} onChange={(e) => setTitle(e.target.value)} />
            </div>
            {playType !== 'live' && (
              <div>
                <label className="label" htmlFor="mk-ins">Instructions (optional)</label>
                <textarea id="mk-ins" className="field" rows={2} maxLength={2000} value={instructions} onChange={(e) => setInstructions(e.target.value)} />
              </div>
            )}
            <div className="flex flex-wrap gap-3" role="radiogroup" aria-label="When">
              {(['now', 'later'] as const).map((w) => (
                <button key={w} role="radio" aria-checked={when === w} onClick={() => setWhen(w)} className={clsx('btn border-2', when === w ? 'border-cs-soft bg-cs/40' : 'border-white/20')}>
                  {w === 'now' ? (playType === 'live' ? 'Start now' : 'Post now') : 'Schedule for later'}
                </button>
              ))}
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              {when === 'later' && (
                <div>
                  <label className="label" htmlFor="mk-open">{playType === 'live' ? 'Game time' : 'Opens'}</label>
                  <input id="mk-open" type="datetime-local" className="field" value={openAt} onChange={(e) => setOpenAt(e.target.value)} />
                </div>
              )}
              {playType !== 'live' && (
                <div>
                  <label className="label" htmlFor="mk-due">Due (optional)</label>
                  <input id="mk-due" type="datetime-local" className="field" value={dueAt} onChange={(e) => setDueAt(e.target.value)} />
                </div>
              )}
              {playType === 'live' && mode !== 'head2head' && (
                <div>
                  <label className="label" htmlFor="mk-min">Game length</label>
                  <select id="mk-min" className="field" value={minutes} onChange={(e) => setMinutes(Number(e.target.value))}>
                    {[3, 5, 6, 7, 8, 10, 12, 15, 20].map((m) => <option key={m} value={m}>{m} minutes</option>)}
                  </select>
                </div>
              )}
              {playType === 'team' && (
                <div>
                  <label className="label" htmlFor="mk-teams">Number of teams</label>
                  <select id="mk-teams" className="field" value={teamCount} onChange={(e) => setTeamCount(Number(e.target.value))}>
                    <option value={0}>Automatic (about 4 per team)</option>
                    {[2, 3, 4, 5, 6, 7, 8].map((n) => <option key={n} value={n}>{n} teams</option>)}
                  </select>
                </div>
              )}
              {playType !== 'live' && (
                <div>
                  <label className="label" htmlFor="mk-limit">Questions per attempt</label>
                  <select id="mk-limit" className="field" value={questionLimit} onChange={(e) => setQuestionLimit(e.target.value)}>
                    <option value="">All {chosenSet?.question_count ?? ''}</option>
                    {[5, 10, 15, 20, 25, 30, 40, 50].filter((n) => n < (chosenSet?.question_count ?? 0)).map((n) => <option key={n} value={n}>Random {n}</option>)}
                  </select>
                </div>
              )}
            </div>
            <div className="grid gap-4 sm:grid-cols-3">
              <label className="flex items-center gap-3 sm:col-span-3">
                <input type="checkbox" className="h-5 w-5 accent-[#e2361f]" checked={graded} onChange={(e) => setGraded(e.target.checked)} />
                {playType === 'live' ? 'Count it as a grade (accuracy during the game)' : 'Counts toward the grade'}
              </label>
              {graded && (
                <>
                  <div>
                    <label className="label" htmlFor="mk-pts">Points</label>
                    <input id="mk-pts" type="number" min={0} max={10000} className="field" value={points} onChange={(e) => setPoints(e.target.value)} />
                  </div>
                  <div className="sm:col-span-2">
                    <label className="label" htmlFor="mk-cat">Gradebook category</label>
                    <select id="mk-cat" className="field" value={categoryName} onChange={(e) => setCategoryName(e.target.value)}>
                      <option value="">Uncategorized</option>
                      {categoryNames.map((n) => <option key={n} value={n}>{n}</option>)}
                    </select>
                  </div>
                </>
              )}
            </div>
            {playType !== 'live' && (
              <details>
                <summary className="cursor-pointer font-bold text-white/80">More options</summary>
                <div className="mt-3 grid gap-3">
                  <div className="max-w-xs">
                    <label className="label" htmlFor="mk-max">Max attempts (blank = unlimited)</label>
                    <input id="mk-max" type="number" min={1} max={100} className="field" value={maxAttempts} onChange={(e) => setMaxAttempts(e.target.value)} />
                  </div>
                  <label className="flex items-center gap-3"><input type="checkbox" className="h-5 w-5 accent-[#e2361f]" checked={allowLate} onChange={(e) => setAllowLate(e.target.checked)} />Allow late work (marked late in the gradebook)</label>
                  <label className="flex items-center gap-3"><input type="checkbox" className="h-5 w-5 accent-[#e2361f]" checked={showAnswers} onChange={(e) => setShowAnswers(e.target.checked)} />Show the correct answer after each question</label>
                </div>
              </details>
            )}
            <button className="btn-good mt-2 py-4 text-xl" disabled={!ready || busy} onClick={create}>
              {busy ? 'Working…' : playType === 'live' ? (when === 'now' ? 'Open the game lobby' : 'Schedule live game') : `Assign to ${classIds.length} class${classIds.length === 1 ? '' : 'es'}`}
            </button>
          </div>
        </Step>
      )}

      <Modal open={libraryOpen} onClose={() => setLibraryOpen(false)} label="Public library" className="max-w-5xl">
        <h2 className="mb-4 pr-8 text-2xl font-bold">Public library</h2>
        <PublicLibrary onPick={(s) => { void qc.invalidateQueries({ queryKey: ['my-sets'] }); setSetId(s.id); setLibraryOpen(false); }} />
      </Modal>
      <Footer />
    </div>
  );
}
