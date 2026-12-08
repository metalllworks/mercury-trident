import { useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import clsx from 'clsx';
import { supabase } from '@/lib/supabase';
import { useMe } from '@/auth/AuthProvider';
import { useRealtimeInvalidate } from '@/lib/queries';
import { useProfiles, UNKNOWN_LOOK } from '@/lib/useProfiles';
import { friendlyError } from '@/lib/errors';
import { compact } from '@/lib/format';
import { toast } from '@/components/toast';
import { play } from '@/lib/sound';
import { Avatar } from '@/features/avatar/Avatar';
import type { Assignment, Attempt, Team } from '@/lib/types';
import { modeInfo } from '../catalog';
import type { AnswerResponse, Feedback, PublicQuestion } from '../engine/types';
import { FeedbackGate, GameBar, QuestionPanel, StatPill, Waiting } from '../ui/common';
import { SubmitSummary, useSubmitAttempt } from './submit';
import { Car, Check, Flag, KeyRound, Vault } from 'lucide-react';
import { Ico } from '@/components/icons';
import { RevealIcon, vaultLook, type RevealLook } from '../ui/reveal';

interface Props {
  assignment: Assignment;
  attempt: Attempt;
  questions: PublicQuestion[];
  answered: string[];
}

/**
 * Team Play: students are auto-grouped into balanced teams. Each student answers every
 * question once (graded on their own first tries); correct answers power their team.
 * All team state is server-authoritative.
 */
export function TeamPlay({ assignment, attempt, questions, answered }: Props) {
  const me = useMe();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const m = modeInfo(assignment.mode);
  const [done, setDone] = useState<Set<string>>(() => new Set(answered));
  const [credits, setCredits] = useState(attempt.credits);
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const [checking, setChecking] = useState(false);
  const [stats, setStats] = useState({ correct: attempt.correct_count, answered: attempt.answered_count });
  const submitter = useSubmitAttempt(attempt.id, assignment.id);
  const streak = useRef(0);

  const teams = useQuery({
    queryKey: ['teams', assignment.id],
    queryFn: async () => {
      const [t, mem] = await Promise.all([
        supabase.from('ce_teams').select('*').eq('assignment_id', assignment.id).order('position'),
        supabase.from('ce_team_members').select('team_id, user_id').eq('assignment_id', assignment.id),
      ]);
      if (t.error) throw t.error;
      if (mem.error) throw mem.error;
      return { teams: t.data, members: mem.data };
    },
  });
  useRealtimeInvalidate('teams', 'ce_teams', `assignment_id=eq.${assignment.id}`, [['teams', assignment.id]]);
  const people = useProfiles(teams.data?.members.map((x) => x.user_id) ?? []);

  const myTeam = teams.data?.teams.find((t) => t.id === attempt.team_id) ?? null;
  const current = useMemo(() => questions.find((q) => !done.has(q.id)) ?? null, [questions, done]);
  const allAnswered = !current;

  async function answer(r: AnswerResponse) {
    if (!current || checking) return;
    setChecking(true);
    const { data, error } = await supabase.rpc('ce_answer_question', { p_attempt: attempt.id, p_question: current.id, p_response: r as never });
    setChecking(false);
    if (error) return toast(friendlyError(error), 'error');
    const res = data as Record<string, unknown>;
    const correct = !!res.correct;
    streak.current = correct ? streak.current + 1 : 0;
    play(correct ? 'correct' : 'wrong');
    setFeedback({
      qid: current.id, response: r, correct, streak: streak.current,
      correct_choices: (res.correct_choices as number[] | null) ?? null,
      accepted_answers: (res.accepted_answers as string[] | null) ?? null,
      explanation: (res.explanation as string | null) ?? null,
      reward: correct ? (assignment.mode === 'classic' ? '+100 for your team' : assignment.mode === 'nitro_relay' ? 'Fuel for your team car!' : '+1 key') : undefined,
    });
    setCredits(Number(res.credits ?? credits));
    setStats({ correct: Number(res.correct_count ?? stats.correct), answered: Number(res.answered_count ?? stats.answered) });
    setDone((d) => new Set(d).add(current.id));
    void qc.invalidateQueries({ queryKey: ['teams', assignment.id] });
  }

  const canFinish = allAnswered && submitter.status === 'idle';

  return (
    <div className="flex min-h-[var(--app-h)] flex-col">
      <GameBar mode={assignment.mode} title={assignment.title} onLeave={() => navigate(`/assignments/${assignment.id}`)}>
        {myTeam && <span className="rounded-full px-3 py-1 text-sm font-bold" style={{ background: myTeam.color }}>{myTeam.name}</span>}
        <span className="hidden rounded-full bg-black/50 px-3 py-1 text-sm font-bold sm:inline">{done.size}/{questions.length}</span>
      </GameBar>
      <main className="flex-1 px-3 py-5 sm:px-6">
        {submitter.status !== 'idle' ? (
          <div className="mx-auto max-w-2xl">
            <Scoreboard mode={assignment.mode} teams={teams.data?.teams ?? []} myTeam={myTeam?.id} questionCount={questions.length} />
            <SubmitSummary state={submitter} onRetry={() => submitter.submit(0)} assignmentId={assignment.id} />
          </div>
        ) : (
          <div className="mx-auto grid w-full max-w-6xl gap-6 lg:grid-cols-[1fr_1fr]">
            <div className="flex flex-col gap-4">
              <div className="flex flex-wrap gap-2">
                <StatPill><Ico icon={Check} className="mr-1" />{stats.correct} / {stats.answered}</StatPill>
                {(assignment.mode === 'territory' || assignment.mode === 'team_vault') && (
                  <StatPill className="text-gold"><Ico icon={assignment.mode === 'territory' ? Flag : KeyRound} className="mr-1" />{credits} {assignment.mode === 'territory' ? 'claims' : 'keys'}</StatPill>
                )}
              </div>
              <FeedbackGate feedback={feedback} question={current}>
                {current ? (
                  <QuestionPanel question={current} onAnswer={answer} disabled={checking} />
                ) : (
                  <Waiting title="All questions answered" sub={credits > 0 ? `Spend your ${credits} ${assignment.mode === 'territory' ? 'claims' : 'keys'} for your team, then turn it in.` : 'Turn it in to lock your grade.'}>
                    <button className="btn-good mt-4 px-8 py-3 text-lg" disabled={!canFinish} onClick={() => submitter.submit(0)}>Turn it in</button>
                  </Waiting>
                )}
              </FeedbackGate>
              {!allAnswered && <p className="text-sm text-white/50">Your grade is your own first-try accuracy. Your correct answers power {myTeam?.name ?? 'your team'}.</p>}
            </div>
            <div className="flex flex-col gap-4">
              {teams.isLoading ? (
                <Waiting title="Finding your team…" />
              ) : (
                <>
                  <Scoreboard mode={assignment.mode} teams={teams.data?.teams ?? []} myTeam={myTeam?.id} questionCount={questions.length} />
                  {assignment.mode === 'territory' && <TeamTerritory assignment={assignment} attempt={attempt} teams={teams.data?.teams ?? []} credits={credits} setCredits={setCredits} />}
                  {assignment.mode === 'team_vault' && <TeamVault assignment={assignment} attempt={attempt} teams={teams.data?.teams ?? []} credits={credits} setCredits={setCredits} />}
                  {myTeam && (
                    <div className="rounded-xl border-2 border-white/15 bg-black/50 p-3">
                      <h3 className="mb-2 text-sm font-bold text-white/60">Your team</h3>
                      <div className="flex flex-wrap gap-2">
                        {teams.data?.members.filter((x) => x.team_id === myTeam.id).map((x) => {
                          const p = people.data?.get(x.user_id);
                          return (
                            <span key={x.user_id} className={clsx('flex items-center gap-1.5 rounded-full bg-black/40 py-0.5 pl-0.5 pr-3 text-sm', x.user_id === me.id && 'font-bold text-cs-soft')}>
                              <Avatar look={p?.look ?? UNKNOWN_LOOK} size={24} /> {p?.display_name ?? '…'}
                            </span>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </>
              )}
            </div>
          </div>
        )}
      </main>
      <span className="sr-only">{m.name}</span>
    </div>
  );
}

function Scoreboard({ mode, teams, myTeam, questionCount }: { mode: string; teams: Team[]; myTeam?: string; questionCount: number }) {
  const max = Math.max(1, ...teams.map((t) => Number(t.score)));
  if (mode === 'nitro_relay') {
    const finish = Math.max(max, questionCount * 10 * 4);
    return (
      <div className="rounded-xl border border-white/20 bg-gradient-to-b from-slate-800 to-slate-900 p-3">
        <h3 className="mb-2 text-sm font-bold text-white/60">Relay race</h3>
        {teams.map((t) => {
          const p = Math.min(100, (Number(t.score) / finish) * 100);
          return (
            <div key={t.id} className="relative flex h-12 items-center border-b border-dashed border-white/15 last:border-0">
              <span className={clsx('w-28 shrink-0 truncate text-sm', t.id === myTeam && 'font-bold')}>{t.name}</span>
              <div className="relative h-full flex-1">
                <span className="absolute top-1/2 -translate-y-1/2 text-3xl transition-[left] duration-700" style={{ left: `calc(${p}% - ${p > 90 ? 36 : 0}px)` }}>
                  <Car size={30} aria-hidden style={{ color: t.color }} />
                </span>
              </div>
            </div>
          );
        })}
      </div>
    );
  }
  const label = (n: number) => (mode === 'territory' ? `${n} tiles` : mode === 'team_vault' ? `${compact(n)} gold` : `${n.toLocaleString()} pts`);
  return (
    <div className="rounded-xl border border-white/20 bg-black/50 p-3">
      <h3 className="mb-2 text-sm font-bold text-white/60">Teams</h3>
      <div className="space-y-2">
        {[...teams].sort((a, b) => Number(b.score) - Number(a.score)).map((t) => (
          <div key={t.id}>
            <div className="flex justify-between text-sm">
              <span className={clsx(t.id === myTeam && 'font-bold')}>{t.name}{t.id === myTeam && ' (you)'}</span>
              <span className="font-bold tabular-nums">{label(Number(t.score))}</span>
            </div>
            <div className="mt-1 h-3 overflow-hidden rounded-full bg-white/10">
              <div className="h-full rounded-full transition-all duration-500" style={{ width: `${(Number(t.score) / max) * 100}%`, background: t.color }} />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function TeamTerritory({ assignment, attempt, teams, credits, setCredits }: { assignment: Assignment; attempt: Attempt; teams: Team[]; credits: number; setCredits: (n: number) => void }) {
  const size = Math.max(6, Math.min(20, Number((assignment.settings as Record<string, unknown>)?.map_size ?? 10)));
  const tiles = useQuery({
    queryKey: ['team-tiles', assignment.id],
    queryFn: async () => {
      const { data, error } = await supabase.from('ce_team_tiles').select('tile, team_id').eq('assignment_id', assignment.id);
      if (error) throw error;
      return new Map(data.map((t) => [t.tile, t.team_id]));
    },
  });
  useRealtimeInvalidate('team-tiles', 'ce_team_tiles', `assignment_id=eq.${assignment.id}`, [['team-tiles', assignment.id]]);
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const color = new Map(teams.map((t) => [t.id, t.color]));
  const mine = attempt.team_id;
  const owned = tiles.data ?? new Map<number, string>();
  const ownsAny = [...owned.values()].includes(mine ?? '');

  function cost(t: number): number | null {
    const o = owned.get(t);
    if (o === mine) return null;
    const x = t % size;
    const adj = [x > 0 ? t - 1 : -1, x < size - 1 ? t + 1 : -1, t - size, t + size].some((n) => n >= 0 && owned.get(n) === mine);
    if (ownsAny && !adj) return null;
    return o ? 2 : 1;
  }

  async function claim(t: number) {
    setBusy(true);
    const { data, error } = await supabase.rpc('ce_team_claim_tile', { p_attempt: attempt.id, p_tile: t });
    setBusy(false);
    if (error) return toast(friendlyError(error), 'error');
    play('click');
    setCredits(Number((data as Record<string, unknown>).credits ?? 0));
    void qc.invalidateQueries({ queryKey: ['team-tiles', assignment.id] });
  }

  return (
    <div className="rounded-xl border border-white/20 bg-[#0b2a3a] p-2">
      <div className="grid gap-[3px]" style={{ gridTemplateColumns: `repeat(${size}, minmax(0, 1fr))` }}>
        {Array.from({ length: size * size }).map((_, t) => {
          const c = cost(t);
          const can = c !== null && c <= credits && !busy;
          const o = owned.get(t);
          return (
            <button
              key={t}
              disabled={!can}
              onClick={() => claim(t)}
              className={clsx('aspect-square rounded-[4px] transition', !o && 'bg-emerald-900/70', can && 'ring-2 ring-white/80 hover:brightness-125', o === mine && 'shadow-[inset_0_0_0_2px_rgba(255,255,255,0.7)]')}
              style={o ? { background: color.get(o) } : undefined}
              aria-label={`Tile ${t}${can ? `, claim for ${c}` : ''}`}
            />
          );
        })}
      </div>
      <p className="mt-2 px-1 text-xs text-white/60">{ownsAny ? 'Empty land next to your team costs 1 claim; a rival’s tile costs 2.' : 'Plant your team’s first flag anywhere empty.'}</p>
    </div>
  );
}

function TeamVault({ assignment, attempt, teams, credits, setCredits }: { assignment: Assignment; attempt: Attempt; teams: Team[]; credits: number; setCredits: (n: number) => void }) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [last, setLast] = useState<{ text: string; look: RevealLook } | null>(null);
  const events = useQuery({
    queryKey: ['team-events', assignment.id],
    queryFn: async () => {
      const { data, error } = await supabase.from('ce_team_events').select('*').eq('assignment_id', assignment.id).neq('kind', 'answer').order('created_at', { ascending: false }).limit(8);
      if (error) throw error;
      return data;
    },
  });
  useRealtimeInvalidate('team-events', 'ce_team_events', `assignment_id=eq.${assignment.id}`, [['team-events', assignment.id]]);
  const names = new Map(teams.map((t) => [t.id, t.name]));

  async function open() {
    setBusy(true);
    const { data, error } = await supabase.rpc('ce_team_open_chest', { p_attempt: attempt.id });
    setBusy(false);
    if (error) return toast(friendlyError(error), 'error');
    const r = data as { kind: string; amount: number; credits: number; target: { name: string } | null };
    setCredits(r.credits);
    const text =
      r.kind === 'steal' ? `Stole ${compact(r.amount)} from ${r.target?.name}` :
      r.kind === 'lose' ? `Lost ${compact(-r.amount)}` :
      r.kind === 'nothing' ? 'Empty vault' :
      r.kind === 'bonus' ? `Bonus +${compact(r.amount)}` : `+${compact(r.amount)} gold`;
    const look = vaultLook(
      r.kind === 'steal' ? { kind: 'steal', pct: 0 } : r.kind === 'lose' ? { kind: 'lose', pct: 0 } : r.kind === 'nothing' ? { kind: 'nothing' } : r.kind === 'bonus' ? { kind: 'double' } : { kind: 'gold', amount: r.amount },
    );
    setLast({ text, look });
    play(r.amount > 0 ? 'coin' : 'wrong');
    void qc.invalidateQueries({ queryKey: ['teams', assignment.id] });
  }

  return (
    <div className="flex flex-col gap-3 rounded-xl border border-yellow-400/40 bg-yellow-950/30 p-4">
      <button onClick={open} disabled={busy || credits < 1} className="flex flex-col items-center gap-2 rounded-xl bg-amber-700 py-6 text-2xl font-bold transition hover:bg-amber-600 disabled:opacity-40">
        <Vault size={56} aria-hidden />
        {credits > 0 ? `Open a vault (${credits} key${credits === 1 ? '' : 's'})` : 'Answer to earn keys'}
      </button>
      {last && (
        <div key={last.text + credits} className="flex items-center justify-center gap-3 animate-pop" role="status">
          <RevealIcon look={last.look} size="sm" />
          <p className="text-xl font-bold">{last.text}</p>
        </div>
      )}
      <ul className="space-y-1 text-sm text-white/80">
        {events.data?.map((e) => (
          <li key={e.id}>
            {names.get(e.team_id)}: {e.kind === 'steal' ? `stole ${compact(Number(e.amount))} from ${names.get(e.target_team_id ?? '')}` : e.kind === 'lose' ? `lost ${compact(-Number(e.amount))}` : e.kind === 'nothing' ? 'opened an empty vault' : `+${compact(Number(e.amount))}`}
          </li>
        ))}
      </ul>
    </div>
  );
}
