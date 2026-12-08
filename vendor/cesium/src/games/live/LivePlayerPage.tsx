import { useEffect, useMemo } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { supabase } from '@/lib/supabase';
import { useAuth, useMe } from '@/auth/AuthProvider';
import { Aurora } from '@/components/Aurora';
import { PageLoader } from '@/components/Spinner';
import { ErrorState } from '@/components/EmptyState';
import { friendlyError } from '@/lib/errors';
import { dateTime } from '@/lib/format';
import { useRealtimeInvalidate } from '@/lib/queries';
import { lookFromProfile } from '@/lib/types';
import { useProfiles, UNKNOWN_LOOK } from '@/lib/useProfiles';
import { Avatar } from '@/features/avatar/Avatar';
import { modeInfo } from '../catalog';
import { LivePlayerClient } from '../engine/player';
import { GameBar, GameTimer, Podium, useGameView, Waiting } from '../ui/common';
import { PLAYER_UI } from '../ui/registry';
import type { LiveSession } from '@/lib/types';
import type { PlayerInfo } from '../engine/types';
import { Check } from 'lucide-react';
import { CoinAmount, Ico } from '@/components/icons';

export function LivePlayerPage() {
  const { sessionId } = useParams();
  const session = useQuery({
    queryKey: ['live-session', sessionId],
    queryFn: async () => {
      const { data, error } = await supabase.from('ce_live_sessions').select('*').eq('id', sessionId!).maybeSingle();
      if (error) throw error;
      return data;
    },
  });
  useRealtimeInvalidate('live-one', 'ce_live_sessions', `id=eq.${sessionId}`, [['live-session', sessionId]], !!sessionId);

  return (
    <div className="min-h-[var(--app-h)]">
      <Aurora intensity={0.6} />
      {session.isLoading ? (
        <PageLoader label="Finding your game…" />
      ) : session.error ? (
        <ErrorState error={friendlyError(session.error)} onRetry={() => session.refetch()} />
      ) : !session.data ? (
        <Waiting title="Game not found" sub="It may have been cancelled, or it’s not in one of your classes.">
          <Link to="/join" className="btn-primary mt-4">Back to activities</Link>
        </Waiting>
      ) : (
        <SessionGate session={session.data} />
      )}
    </div>
  );
}

function SessionGate({ session }: { session: LiveSession }) {
  if (session.status === 'scheduled') {
    return (
      <>
        <GameBar mode={session.mode} title={session.title} />
        <Waiting title={session.title} sub={`Scheduled for ${dateTime(session.scheduled_for)}. This page will start automatically when your teacher opens it.`}>
          <HowTo mode={session.mode} />
        </Waiting>
      </>
    );
  }
  if (session.status === 'cancelled') {
    return (
      <Waiting title="This game was cancelled">
        <Link to="/" className="btn-primary mt-4">Go home</Link>
      </Waiting>
    );
  }
  if (session.status === 'ended') return <EndedResults session={session} />;
  return <LiveGame session={session} />;
}

function HowTo({ mode }: { mode: string }) {
  const m = modeInfo(mode);
  return (
    <ul className="mt-6 max-w-lg space-y-2 text-left text-white/85">
      {m.howTo.map((h) => (
        <li key={h} className="flex gap-2"><span aria-hidden>•</span>{h}</li>
      ))}
    </ul>
  );
}

function LiveGame({ session }: { session: LiveSession }) {
  const me = useMe();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const client = useMemo(() => new LivePlayerClient(session.id, me.id, session.mode), [session.id, me.id, session.mode]);
  useEffect(() => {
    client.connect();
    return () => client.dispose();
  }, [client]);
  const view = useGameView(client);
  const Mode = PLAYER_UI[session.mode];

  // After the host saves results, refresh coins.
  useEffect(() => {
    if (view.phase === 'ended') {
      const t = window.setTimeout(() => {
        void qc.invalidateQueries({ queryKey: ['profile'] });
        void qc.invalidateQueries({ queryKey: ['live-session', session.id] });
      }, 2500);
      return () => window.clearTimeout(t);
    }
  }, [view.phase, qc, session.id]);

  return (
    <div className="flex min-h-[var(--app-h)] flex-col">
      <GameBar mode={session.mode} title={session.title} onLeave={() => navigate('/')}>
        {view.phase === 'playing' && session.mode !== 'head2head' && <GameTimer endsAt={view.endsAt} client={client} />}
        {view.phase === 'playing' && <span className="hidden rounded-full bg-black/50 px-3 py-1 text-sm font-bold sm:inline"><Ico icon={Check} className="mr-1" />{view.stats.correct}/{view.stats.answered}</span>}
      </GameBar>
      {!view.hostOnline && view.phase !== 'connecting' && view.phase !== 'ended' && (
        <div className="bg-amber-600 px-4 py-2 text-center font-bold text-black" role="status">
          Waiting for your teacher’s screen to reconnect… your progress is safe.
        </div>
      )}
      <main className="flex-1 px-3 py-5 sm:px-6">
        {view.phase === 'connecting' && (
          <Waiting title="Joining…" sub="You’re on the roster already. No code needed.">
            <p className="mt-4 text-sm text-white/50">If this takes more than a few seconds, make sure your teacher has the game open.</p>
          </Waiting>
        )}
        {view.phase === 'lobby' && (
          <Waiting title="You’re in!" sub="Waiting for your teacher to start the game.">
            <Avatar look={lookFromProfile(me)} size={140} ring className="mt-4" />
            <p className="mt-2 text-xl font-bold">{me.display_name}</p>
            <div className="mt-6 flex max-w-2xl flex-wrap justify-center gap-2">
              {Object.values(view.roster).filter((p) => p.id !== me.id).slice(0, 40).map((p: PlayerInfo) => (
                <span key={p.id} className="flex items-center gap-1.5 rounded-full bg-black/50 py-1 pl-1 pr-3 text-sm animate-pop">
                  <Avatar look={p.look} size={24} /> {p.name}
                </span>
              ))}
            </div>
            <HowTo mode={session.mode} />
          </Waiting>
        )}
        {view.phase === 'playing' && Mode && <Mode view={view} client={client} />}
        {view.phase === 'ended' && (
          client.kicked ? (
            <Waiting title="You were removed from this game"><Link to="/" className="btn-primary mt-4">Go home</Link></Waiting>
          ) : (
            <Podium standings={view.standings ?? []} roster={view.roster} me={me.id}>
              <p className="mt-6 text-white/70">Coins and stats are added to your profile when your teacher’s screen saves the results.</p>
              <div className="mt-4 flex gap-3">
                <Link to="/" className="btn-primary">Home</Link>
                <Link to="/profile" className="btn-ghost">My profile</Link>
              </div>
            </Podium>
          )
        )}
      </main>
    </div>
  );
}

function EndedResults({ session }: { session: LiveSession }) {
  const { profile } = useAuth();
  const results = useQuery({
    queryKey: ['live-results', session.id],
    queryFn: async () => {
      const { data, error } = await supabase.from('ce_live_results').select('*').eq('session_id', session.id).order('rank');
      if (error) throw error;
      return data;
    },
  });
  const people = useProfiles(results.data?.map((r) => r.user_id) ?? []);
  if (results.isLoading) return <PageLoader />;
  const roster: Record<string, PlayerInfo> = {};
  results.data?.forEach((r) => {
    const p = people.data?.get(r.user_id);
    roster[r.user_id] = { id: r.user_id, name: p?.display_name ?? 'Player', look: p?.look ?? UNKNOWN_LOOK };
  });
  const mine = results.data?.find((r) => r.user_id === profile?.id);
  return (
    <>
      <GameBar mode={session.mode} title={session.title} />
      <Podium standings={(results.data ?? []).map((r) => ({ id: r.user_id, score: Number(r.score), label: `${r.correct}/${r.answered} correct` }))} roster={roster} me={profile?.id}>
        {mine ? (
          <p className="mt-6 text-xl">You earned <b className="text-gold"><CoinAmount value={mine.coins_awarded} srLabel={false} /></b> coins, {mine.correct}/{mine.answered} correct</p>
        ) : (
          <p className="mt-6 text-white/70">You didn’t play in this game.</p>
        )}
        <Link to="/" className="btn-primary mt-6">Home</Link>
      </Podium>
    </>
  );
}
