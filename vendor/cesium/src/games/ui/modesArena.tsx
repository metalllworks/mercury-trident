import { useMemo, useState } from 'react';
import clsx from 'clsx';
import { PLAYER_COLORS } from '@/lib/colors';
import type { PlayerInfo, PublicQuestion } from '../engine/types';
import { FeedbackGate, Leaderboard, PlayerChip, QuestionPanel, StatPill, useNow, Waiting } from './common';
import { Feed, type ModeHostProps, type ModePlayerProps } from './modesBasic';
import type { H2HPriv, H2HPub } from '../modes/head2head';
import { claimCost, type TerritoryPriv, type TerritoryPub } from '../modes/territory';
import { Flag, Map as MapIcon, Users, Zap } from 'lucide-react';
import { Ico } from '@/components/icons';

// ---------------------------------------------------------------------------
// Head2Head
// ---------------------------------------------------------------------------
function TimerBar({ startedAt, endsAt, now }: { startedAt: number; endsAt: number; now: number }) {
  const pct = Math.max(0, Math.min(100, ((endsAt - now) / Math.max(1, endsAt - startedAt)) * 100));
  return (
    <div className="h-3 overflow-hidden rounded-full bg-white/10" role="progressbar" aria-valuenow={Math.round(pct)} aria-label="Time left">
      <div className={clsx('h-full transition-[width] duration-200 ease-linear', pct < 25 ? 'bg-red-500' : 'bg-cs-soft')} style={{ width: `${pct}%` }} />
    </div>
  );
}

export function H2HPlayer({ view, client }: ModePlayerProps) {
  const pub = view.pub as H2HPub | null;
  const priv = view.priv as H2HPriv | null;
  useNow(150);
  const now = client.now();
  const [picked, setPicked] = useState<{ qid: string; choice: number | null } | null>(null);
  if (!pub || !priv) return <Waiting title="Get ready…" />;

  const status = !priv.alive ? (priv.spectator ? 'You joined after the start, so you’re watching this one.' : `Eliminated in round ${priv.outRound}. Watching…`) : null;

  if (pub.phase === 'countdown') {
    return <Waiting title={`Starting in ${Math.max(0, Math.ceil((pub.endsAt - now) / 1000))}…`} sub="Fastest correct answer earns the most points. Bottom 5% are eliminated every round." />;
  }

  const q = view.question;
  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <StatPill>Round {pub.round}</StatPill>
        <StatPill><Ico icon={Users} className="mr-1" />{pub.alive.length} / {pub.total} left</StatPill>
        <StatPill>{priv.score.toLocaleString()} pts</StatPill>
        {status && <span className="rounded-full bg-red-900/70 px-3 py-1 text-sm font-bold">{status}</span>}
      </div>
      {pub.phase === 'question' && q ? (
        <>
          <TimerBar startedAt={pub.startedAt} endsAt={pub.endsAt} now={now} />
          {priv.alive && !priv.answered ? (
            <FeedbackGate feedback={null} question={q}>
              <QuestionPanel
                question={q}
                onAnswer={(r) => {
                  setPicked({ qid: q.id, choice: 'choice' in r ? r.choice : null });
                  client.answer(q.id, r);
                }}
                disabled={view.checking}
              />
            </FeedbackGate>
          ) : priv.alive ? (
            <Waiting title={view.feedback?.qid === q.id ? (view.feedback.correct ? 'Locked in: correct' : 'Locked in: not quite') : 'Answer locked in!'} sub={`${pub.answeredCount} of ${pub.alive.length} answered`} />
          ) : (
            <QuestionPanel question={q} onAnswer={() => undefined} disabled />
          )}
        </>
      ) : pub.phase === 'reveal' ? (
        <RevealCard pub={pub} priv={priv} roster={view.roster} me={view.me} question={q ?? null} picked={picked} />
      ) : pub.phase === 'done' ? (
        <Waiting title={pub.winner === view.me ? 'You won Head2Head!' : `${view.roster[pub.winner ?? '']?.name ?? 'Someone'} wins!`} />
      ) : (
        <Waiting title="Next question coming…" />
      )}
    </div>
  );
}

function RevealCard({ pub, priv, roster, me, question, picked }: { pub: H2HPub; priv: H2HPriv; roster: Record<string, PlayerInfo>; me: string; question: PublicQuestion | null; picked: { qid: string; choice: number | null } | null }) {
  const out = pub.lastOut.includes(me);
  return (
    <div className={clsx('flex flex-col items-center gap-4 rounded-xl border p-6 text-center animate-pop', out ? 'border-red-400 bg-red-950/70' : priv.last?.correct ? 'border-green-400 bg-green-950/60' : 'border-white/20 bg-black/60')}>
      <p className="text-4xl font-bold">{out ? 'Eliminated!' : priv.last?.correct ? `+${priv.last.points} points` : priv.alive ? 'Survived!' : 'Round over'}</p>
      {priv.last && <p className="text-lg">{priv.last.correct ? `Correct in ${(priv.last.ms / 1000).toFixed(2)}s` : 'Wrong answer'}</p>}
      {!priv.last && priv.alive && <p className="text-lg text-white/70">No answer this round</p>}
      {pub.fastest && <p className="text-white/80"><Ico icon={Zap} className="mr-1" />Fastest: <b>{roster[pub.fastest.id]?.name}</b> ({(pub.fastest.ms / 1000).toFixed(2)}s)</p>}
      {question && pub.reveal && question.kind !== 'typed' && (
        <p className="text-white/80">Answer: <b>{pub.reveal.correct_choices.map((i) => question.choices[i]).join(' / ')}</b>{picked?.qid === question.id && picked.choice !== null && !pub.reveal.correct_choices.includes(picked.choice) && <span className="text-red-300"> (you picked {question.choices[picked.choice]})</span>}</p>
      )}
      {question && pub.reveal && question.kind === 'typed' && <p className="text-white/80">Answer: <b>{pub.reveal.accepted_answers[0]}</b></p>}
      {pub.lastOut.length > 0 && (
        <div>
          <p className="text-sm font-bold text-red-300">Eliminated</p>
          <div className="mt-2 flex flex-wrap justify-center gap-2">
            {pub.lastOut.map((id) => <PlayerChip key={id} roster={roster} id={id} me={me} size={28} className="rounded-full bg-black/40 py-0.5 pl-0.5 pr-3" />)}
          </div>
        </div>
      )}
    </div>
  );
}

export function H2HHost({ view, question, now }: ModeHostProps & { question: PublicQuestion | null; now: number }) {
  const pub = view.pub as H2HPub | null;
  if (!pub) return null;
  if (pub.phase === 'countdown') {
    return <Waiting title={`First question in ${Math.max(0, Math.ceil((pub.endsAt - now) / 1000))}…`} sub={`${pub.total} players. Bottom 5% are out every round.`} />;
  }
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-3 text-xl">
          <StatPill>Round {pub.round}</StatPill>
          <StatPill><Ico icon={Users} className="mr-1" />{pub.alive.length} still in</StatPill>
          {pub.phase === 'question' && <StatPill>{pub.answeredCount} / {pub.alive.length} answered</StatPill>}
        </div>
        {question && (pub.phase === 'question' || pub.phase === 'reveal') && (
          <>
            {pub.phase === 'question' && <TimerBar startedAt={pub.startedAt} endsAt={pub.endsAt} now={now} />}
            <QuestionPanel question={question} onAnswer={() => undefined} disabled reveal={pub.phase === 'reveal' ? pub.reveal?.correct_choices ?? [] : null} />
            {pub.phase === 'reveal' && question.kind === 'typed' && pub.reveal && <p className="text-center text-2xl">Answer: <b>{pub.reveal.accepted_answers[0]}</b></p>}
          </>
        )}
        {pub.phase === 'reveal' && pub.lastOut.length > 0 && (
          <div className="rounded-xl border-2 border-red-400/60 bg-red-950/50 p-4">
            <p className="font-bold text-red-300">Eliminated this round</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {pub.lastOut.map((id) => <PlayerChip key={id} roster={view.roster} id={id} size={32} className="rounded-full bg-black/40 py-0.5 pl-0.5 pr-3" />)}
            </div>
          </div>
        )}
        {pub.phase === 'done' && <Waiting title={`${view.roster[pub.winner ?? '']?.name ?? 'Winner'} wins!`} />}
      </div>
      <Leaderboard rows={pub.leaders.map(([id, s]) => ({ id, label: `${s.toLocaleString()}` }))} roster={view.roster} title="Top scores" big icon={<Zap size={22} className="text-amber-300" aria-hidden />} />
    </div>
  );
}

// ---------------------------------------------------------------------------
// Territory
// ---------------------------------------------------------------------------
function TerritoryMap({ pub, roster, me, claims, onClaim }: { pub: TerritoryPub; roster: Record<string, PlayerInfo>; me?: string; claims?: number; onClaim?: (tile: number) => void }) {
  const myIndex = me ? pub.ids.indexOf(me) : -1;
  const affordable = useMemo(() => {
    if (!onClaim || claims === undefined) return new Set<number>();
    const s = new Set<number>();
    pub.owner.forEach((_, t) => {
      const c = claimCost(pub, myIndex === -1 ? pub.ids.length : myIndex, t);
      if (c !== null && c <= claims) s.add(t);
    });
    return s;
  }, [pub, myIndex, claims, onClaim]);

  return (
    <div className="overflow-x-auto rounded-xl border border-white/20 bg-[#0b2a3a] p-2 scrollbar-thin">
      <div className="grid min-w-[480px] gap-[3px]" style={{ gridTemplateColumns: `repeat(${pub.w}, minmax(0, 1fr))` }}>
        {pub.owner.map((o, t) => {
          const color = o === -1 ? null : PLAYER_COLORS[o % PLAYER_COLORS.length];
          const can = affordable.has(t);
          const mine = o !== -1 && o === myIndex;
          return (
            <button
              key={t}
              disabled={!can}
              onClick={() => onClaim?.(t)}
              title={o === -1 ? 'Empty land' : roster[pub.ids[o]!]?.name}
              className={clsx(
                'aspect-square rounded-[4px] transition',
                o === -1 ? 'bg-emerald-900/70' : '',
                can && 'cursor-pointer ring-2 ring-white/80 hover:brightness-125 hover:ring-white',
                mine && 'shadow-[inset_0_0_0_2px_rgba(255,255,255,0.7)]',
              )}
              style={color ? { background: color } : undefined}
              aria-label={`Tile ${t}${o === -1 ? ' empty' : ` owned by ${roster[pub.ids[o]!]?.name ?? 'someone'}`}${can ? ', claimable' : ''}`}
            />
          );
        })}
      </div>
    </div>
  );
}

export function TerritoryPlayer({ view, client }: ModePlayerProps) {
  const pub = view.pub as TerritoryPub | null;
  const priv = view.priv as TerritoryPriv | null;
  if (!pub || !priv) return <Waiting title="Drawing the map…" />;
  const color = priv.index >= 0 ? PLAYER_COLORS[priv.index % PLAYER_COLORS.length] : '#fff';
  return (
    <div className="mx-auto grid w-full max-w-6xl gap-6 lg:grid-cols-[1.2fr_1fr]">
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <span className="h-6 w-6 rounded-md border-2 border-white" style={{ background: color }} aria-hidden />
          <StatPill><Ico icon={Flag} className="mr-1" />{priv.claims} claim{priv.claims === 1 ? '' : 's'}</StatPill>
          <StatPill><Ico icon={MapIcon} className="mr-1" />{priv.tiles} tiles</StatPill>
        </div>
        <p className="text-sm text-white/70">{priv.tiles === 0 ? 'Tap any empty tile to plant your flag.' : 'Tap a glowing tile: empty land costs 1, a rival’s tile costs 2.'}</p>
        <TerritoryMap pub={pub} roster={view.roster} me={view.me} claims={priv.claims} onClaim={(tile) => client.act({ type: 'claim', tile })} />
      </div>
      <FeedbackGate feedback={view.feedback} question={view.question}>
        {view.question ? (
          <QuestionPanel question={view.question} onAnswer={(r) => client.answer(view.question!.id, r)} disabled={view.checking} compact />
        ) : (
          <Waiting title="…" />
        )}
      </FeedbackGate>
    </div>
  );
}

export function TerritoryHost({ view }: ModeHostProps) {
  const pub = view.pub as TerritoryPub | null;
  if (!pub) return null;
  return (
    <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
      <TerritoryMap pub={pub} roster={view.roster} />
      <div className="flex flex-col gap-4">
        <Leaderboard rows={view.standings.map((s) => ({ id: s.id, label: s.label }))} roster={view.roster} title="Most land" big icon={<Flag size={22} className="text-teal-300" aria-hidden />} />
        <Feed view={view} />
      </div>
    </div>
  );
}
