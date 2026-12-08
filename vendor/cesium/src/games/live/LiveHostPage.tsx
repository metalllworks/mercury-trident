import { useEffect, useMemo, useState, useSyncExternalStore } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import clsx from 'clsx';
import { supabase } from '@/lib/supabase';
import { useAuth, useMe } from '@/auth/AuthProvider';
import { Aurora } from '@/components/Aurora';
import { PageLoader } from '@/components/Spinner';
import { ErrorState } from '@/components/EmptyState';
import { ConfirmDialog } from '@/components/Modal';
import { toast } from '@/components/toast';
import { friendlyError } from '@/lib/errors';
import { dateTime, periodLabel, plural } from '@/lib/format';
import { useRoster, useClassFromList } from '@/lib/queries';
import { lookFromProfile, type LiveSession } from '@/lib/types';
import { Avatar } from '@/features/avatar/Avatar';
import { modeInfo } from '../catalog';
import { getModule } from '../modes';
import { LiveHost, type HostView } from '../engine/host';
import type { PlayerInfo, PublicQuestion, QuestionKeyData } from '../engine/types';
import { GameBar, Podium, useNow, Waiting, formatClock } from '../ui/common';
import { HOST_UI } from '../ui/registry';
import { H2HHost } from '../ui/modesArena';
import type { H2HPub } from '../modes/head2head';
import { Check, Timer } from 'lucide-react';
import { Ico, ModeIcon } from '@/components/icons';

export function LiveHostPage() {
  const { sessionId } = useParams();
  const me = useMe();
  const session = useQuery({
    queryKey: ['live-session', sessionId],
    queryFn: async () => {
      const { data, error } = await supabase.from('ce_live_sessions').select('*').eq('id', sessionId!).maybeSingle();
      if (error) throw error;
      return data;
    },
  });

  if (session.isLoading) return <><Aurora intensity={0.6} /><PageLoader /></>;
  if (session.error) return <ErrorState error={friendlyError(session.error)} onRetry={() => session.refetch()} />;
  if (!session.data || session.data.host_id !== me.id) {
    return (
      <Waiting title="This isn’t your live game">
        <Link to="/" className="btn-primary mt-4">Go home</Link>
      </Waiting>
    );
  }
  return (
    <div className="min-h-[var(--app-h)]">
      <Aurora intensity={0.5} />
      <HostGate session={session.data} refetch={() => session.refetch()} />
    </div>
  );
}

function HostGate({ session, refetch }: { session: LiveSession; refetch: () => void }) {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);

  async function setStatus(status: 'lobby' | 'cancelled') {
    setBusy(true);
    const { error } = await supabase.from('ce_live_sessions').update({ status }).eq('id', session.id);
    setBusy(false);
    if (error) return toast(friendlyError(error), 'error');
    if (status === 'cancelled') navigate(`/classes/${session.class_id}`);
    else refetch();
  }

  if (session.status === 'scheduled') {
    return (
      <>
        <GameBar mode={session.mode} title={session.title} onLeave={() => navigate(-1)} />
        <Waiting title={session.title} sub={`Scheduled for ${dateTime(session.scheduled_for)}. Open the lobby when you’re ready. Your whole class is added for you.`}>
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            <button className="btn-primary px-8 py-3 text-lg" disabled={busy} onClick={() => setStatus('lobby')}>Open lobby now</button>
            <button className="btn-ghost" disabled={busy} onClick={() => setStatus('cancelled')}>Cancel game</button>
          </div>
        </Waiting>
      </>
    );
  }
  if (session.status === 'cancelled') {
    return <Waiting title="This game was cancelled"><Link to="/make" className="btn-primary mt-4">Make another</Link></Waiting>;
  }
  if (session.status === 'ended') return <HostEnded session={session} />;
  return <HostLoader session={session} />;
}

function HostLoader({ session }: { session: LiveSession }) {
  const roster = useRoster(session.class_id);
  const qs = useQuery({
    queryKey: ['host-questions', session.set_id],
    enabled: !!session.set_id,
    queryFn: async () => {
      const [q, k] = await Promise.all([
        supabase.from('ce_questions').select('id, kind, prompt, image_url, choices, time_limit').eq('set_id', session.set_id!).order('position'),
        supabase.from('ce_question_keys').select('question_id, correct_choices, accepted_answers, explanation').eq('set_id', session.set_id!),
      ]);
      if (q.error) throw q.error;
      if (k.error) throw k.error;
      return { questions: q.data as PublicQuestion[], keys: new Map<string, QuestionKeyData>(k.data.map((x) => [x.question_id, x])) };
    },
    staleTime: Infinity,
  });
  if (!session.set_id) return <ErrorState error="This game's question set was deleted." />;
  if (roster.isLoading || qs.isLoading) return <PageLoader label="Setting up the game…" />;
  if (roster.error || qs.error) return <ErrorState error={friendlyError(roster.error ?? qs.error)} />;
  if (!qs.data!.questions.length) return <ErrorState error="This set has no questions." />;
  const players: PlayerInfo[] = roster.data!.map((r) => ({ id: r.id, name: r.display_name, look: lookFromProfile(r) }));
  return <HostRunner session={session} players={players} questions={qs.data!.questions} keys={qs.data!.keys} />;
}

function HostRunner({ session, players, questions, keys }: { session: LiveSession; players: PlayerInfo[]; questions: PublicQuestion[]; keys: Map<string, QuestionKeyData> }) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { isAdmin } = useAuth();
  const { cls } = useClassFromList(session.class_id);
  const settings = (session.settings ?? {}) as Record<string, unknown>;
  const minutes = Number(settings.duration_minutes ?? modeInfo(session.mode).defaultMinutes ?? 7);

  const host = useMemo(
    () =>
      new LiveHost({
        sessionId: session.id,
        module: getModule(session.mode),
        questions,
        keys,
        classRoster: players,
        settings: {
          // Head2Head runs until one player is left (with a generous safety cap)
          durationMs: session.mode === 'head2head' ? 45 * 60_000 : minutes * 60_000,
          expectedPlayers: players.length,
          seed: Math.floor(Math.random() * 1e9),
          ...settings,
        },
        onStatus: async (status) => {
          const { error } = await supabase.from('ce_live_sessions').update({ status }).eq('id', session.id);
          if (error && !/running to running/.test(error.message)) throw error;
        },
        onFinish: async (results) => {
          const { error } = await supabase.rpc('ce_finish_live_session', { p_session: session.id, p_results: results as never });
          if (error && !/already ended/i.test(error.message)) throw new Error(friendlyError(error));
          void qc.invalidateQueries({ queryKey: ['live-sessions'] });
        },
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [session.id],
  );

  useEffect(() => {
    if (session.status === 'running' && host.core.phase === 'lobby') host.resumeRunning();
    host.connect();
    return () => host.dispose();
  }, [host]); // eslint-disable-line react-hooks/exhaustive-deps

  const view = useSyncExternalStore(host.subscribe, host.getView, host.getView);
  const now = useNow(250);
  const [confirmEnd, setConfirmEnd] = useState(false);
  const [starting, setStarting] = useState(false);

  // Warn before closing the tab mid-game: the teacher's browser runs the game.
  useEffect(() => {
    if (view.phase !== 'playing') return;
    const h = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = '';
    };
    window.addEventListener('beforeunload', h);
    return () => window.removeEventListener('beforeunload', h);
  }, [view.phase]);

  const m = modeInfo(session.mode);
  const joined = Object.values(view.roster).filter((p) => p.connected);
  const HostMode = HOST_UI[session.mode];
  const h2hQuestion = session.mode === 'head2head' ? (() => {
    const pub = view.pub as H2HPub | null;
    return pub?.qid ? questions.find((q) => q.id === pub.qid) ?? null : null;
  })() : null;

  return (
    <div className="flex min-h-[var(--app-h)] flex-col">
      <GameBar mode={session.mode} title={`${session.title}${cls ? `, ${cls.name} (${periodLabel(cls.period)} period)` : ''}`}>
        {view.phase === 'playing' && view.endsAt && session.mode !== 'head2head' && (
          <span className={clsx('rounded-full bg-black/50 px-3 py-1 text-lg font-bold', view.endsAt - now < 30_000 && 'text-red-300')}><Ico icon={Timer} className="mr-1" />{formatClock(view.endsAt - now)}</span>
        )}
        {view.phase === 'playing' && session.mode !== 'head2head' && (
          <button className="rounded-lg border-2 border-white/40 px-3 py-1 text-sm font-bold hover:bg-white/10" onClick={() => host.addTime(60_000)}>+1 min</button>
        )}
        <span className={clsx('rounded-full px-3 py-1 text-sm font-bold', view.channelOk ? 'bg-green-700/70' : 'bg-amber-600/80')}>
          {view.channelOk ? `${joined.length} online` : 'Connecting…'}
        </span>
        {view.phase === 'playing' && <button className="btn-danger btn-sm" onClick={() => setConfirmEnd(true)}>End game</button>}
        {view.phase === 'lobby' && <button className="rounded-lg border-2 border-white/40 px-3 py-1 text-sm font-bold hover:bg-white/10" onClick={() => navigate(`/classes/${session.class_id}`)}>Exit</button>}
      </GameBar>

      <main className="flex-1 px-3 py-6 sm:px-8">
        {view.phase === 'lobby' && (
          <div className="mx-auto max-w-6xl">
            <div className="text-center">
              <ModeIcon mode={m.id} size={64} className="mx-auto" />
              <h1 className="mt-2 text-4xl font-bold sm:text-6xl">{m.name}</h1>
              <p className="mt-3 text-xl text-white/80 sm:text-2xl">Everyone in {cls ? `${cls.name} (${cls.period})` : 'this class'} is already in this game. Students just open Cinnabar; there’s no code to type.</p>
              <p className="mt-2 text-lg text-white/60">{joined.length} of {Object.keys(view.roster).length} online, {plural(questions.length, 'question')}, {session.mode === 'head2head' ? 'last one standing' : `${minutes} min`}</p>
              <button
                className="btn-good mt-6 px-12 py-4 text-2xl"
                disabled={starting || joined.length < (m.minPlayers ?? 1)}
                onClick={async () => {
                  setStarting(true);
                  try {
                    await host.start();
                  } catch (e) {
                    toast(friendlyError(e), 'error');
                  } finally {
                    setStarting(false);
                  }
                }}
              >
                {starting ? 'Starting…' : joined.length < (m.minPlayers ?? 1) ? `Waiting for ${m.minPlayers ?? 1}+ players` : 'Start game'}
              </button>
              {isAdmin && (
                <div className="mt-4 flex flex-wrap items-center justify-center gap-2 text-sm text-white/70">
                  <span>Admin testing:</span>
                  {[1, 3, 8].map((n) => (
                    <button key={n} className="btn-ghost btn-sm" onClick={() => host.addBots(n)}>Add {n} bot{n === 1 ? '' : 's'}</button>
                  ))}
                </div>
              )}
            </div>
            <div className="mt-10 grid grid-cols-3 gap-3 sm:grid-cols-5 lg:grid-cols-7">
              {Object.values(view.roster)
                .sort((a, b) => Number(b.connected) - Number(a.connected) || a.name.localeCompare(b.name))
                .map((p) => (
                  <div key={p.id} className={clsx('flex flex-col items-center gap-1 rounded-xl p-2 text-center transition', p.connected ? 'bg-cs/30 animate-pop' : 'opacity-35')}>
                    <Avatar look={p.look} size={64} />
                    <span className="w-full truncate text-sm font-bold">{p.name}</span>
                    {p.connected && (
                      <button className="text-[11px] text-white/50 underline hover:text-red-300" onClick={() => host.kick(p.id)}>remove</button>
                    )}
                  </div>
                ))}
            </div>
          </div>
        )}

        {view.phase === 'playing' && (
          <div className="mx-auto max-w-[1600px]">
            {session.mode === 'head2head' ? (
              <H2HHost view={view} question={h2hQuestion} now={now} />
            ) : HostMode ? (
              <HostMode view={view} />
            ) : null}
            <HostFooter view={view} />
          </div>
        )}

        {view.phase === 'ended' && (
          <Podium standings={view.standings} roster={view.roster}>
            <div className="mt-6 flex flex-col items-center gap-3">
              {view.saveState === 'saving' && <p className="text-white/70">Saving results, coins and grades…</p>}
              {view.saveState === 'saved' && <p className="font-bold text-green-300"><Ico icon={Check} className="mr-1" />Results saved. Coins sent{session.assignment_id ? ' and grades recorded' : ''}.</p>}
              {view.saveState === 'error' && (
                <>
                  <p className="text-red-300">Couldn’t save results: {view.saveError}</p>
                  <button className="btn-primary" onClick={() => host.finish()}>Try again</button>
                </>
              )}
              <div className="flex gap-3">
                <Link to={`/classes/${session.class_id}`} className="btn-ghost">Back to class</Link>
                <Link to={`/make?class=${session.class_id}`} className="btn-primary">Play another</Link>
              </div>
            </div>
          </Podium>
        )}
      </main>

      <ConfirmDialog
        open={confirmEnd}
        title="End the game now?"
        body="Final standings are saved and coins are handed out."
        confirmLabel="End game"
        danger
        onClose={() => setConfirmEnd(false)}
        onConfirm={() => {
          setConfirmEnd(false);
          void host.finish();
        }}
      />
    </div>
  );
}

function HostFooter({ view }: { view: HostView }) {
  const offline = Object.values(view.roster).filter((p) => p.joined && !p.connected);
  if (!offline.length) return null;
  return <p className="mt-6 text-sm text-white/50">Reconnecting: {offline.map((p) => p.name).join(', ')}</p>;
}

function HostEnded({ session }: { session: LiveSession }) {
  const results = useQuery({
    queryKey: ['live-results', session.id],
    queryFn: async () => {
      const { data, error } = await supabase.from('ce_live_results').select('*').eq('session_id', session.id).order('rank');
      if (error) throw error;
      return data;
    },
  });
  const roster = useRoster(session.class_id);
  if (results.isLoading || roster.isLoading) return <PageLoader />;
  const r: Record<string, PlayerInfo> = {};
  roster.data?.forEach((p) => (r[p.id] = { id: p.id, name: p.display_name, look: lookFromProfile(p) }));
  return (
    <>
      <GameBar mode={session.mode} title={session.title} />
      <Podium standings={(results.data ?? []).map((x) => ({ id: x.user_id, score: Number(x.score), label: `${x.correct}/${x.answered} correct, ${x.coins_awarded} coins` }))} roster={r}>
        <div className="mt-6 flex gap-3">
          <Link to={`/classes/${session.class_id}`} className="btn-ghost">Back to class</Link>
          <Link to={`/make?class=${session.class_id}`} className="btn-primary">Play another</Link>
        </div>
      </Podium>
    </>
  );
}
