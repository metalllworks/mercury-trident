import clsx from 'clsx';
import { Avatar } from '@/features/avatar/Avatar';
import { UNKNOWN_LOOK } from '@/lib/useProfiles';
import { compact, money } from '@/lib/format';
import type { PlayerInfo } from '../engine/types';
import { FeedbackGate, Leaderboard, PlayerChip, QuestionPanel, StatPill, useNow, Waiting } from './common';
import { Feed, type ModeHostProps, type ModePlayerProps } from './modesBasic';
import type { NitroPriv, NitroPub } from '../modes/nitro';
import type { TycoonPriv, TycoonPub } from '../modes/tycoon';
import { TEAM_COLORS, TEAM_NAMES, type TugPriv, type TugPub } from '../modes/tugOfWar';
import { Atom, Bot, Brain, Citrus, Coins, Cpu, Croissant, Droplets, Factory, Flag, Flame, Shield, Wind } from 'lucide-react';
import { Ico } from '@/components/icons';

const MACHINE_ICONS = [Citrus, Croissant, Bot, Factory, Cpu, Atom];

// ---------------------------------------------------------------------------
// Nitro Race
// ---------------------------------------------------------------------------
function Track({ pub, roster, me, maxLanes = 8, big = false }: { pub: NitroPub; roster: Record<string, PlayerInfo>; me?: string; maxLanes?: number; big?: boolean }) {
  const sorted = [...pub.racers].sort((a, b) => (a[2] ?? 999) - (b[2] ?? 999) || b[1] - a[1]);
  let lanes = sorted.slice(0, maxLanes);
  if (me && !lanes.some((r) => r[0] === me)) {
    const mine = sorted.find((r) => r[0] === me);
    if (mine) lanes = [...lanes.slice(0, maxLanes - 1), mine];
  }
  return (
    <div className="rounded-xl border border-white/20 bg-gradient-to-b from-slate-800 to-slate-900 p-2 sm:p-3">
      {lanes.map(([id, pos, place]) => {
        const pct = Math.min(100, (pos / pub.track) * 100);
        return (
          <div key={id} className={clsx('relative flex items-center border-b border-dashed border-white/15 last:border-0', big ? 'h-16' : 'h-12')}>
            <span className={clsx('w-24 shrink-0 truncate pr-2 text-xs sm:w-32 sm:text-sm', id === me && 'font-bold text-cs-soft')}>{roster[id]?.name ?? '…'}</span>
            <div className="relative h-full flex-1">
              <div className="absolute inset-y-1 right-0 w-3 bg-[repeating-linear-gradient(0deg,#fff_0_6px,#000_6px_12px)] opacity-80" aria-hidden />
              <div className="absolute top-1/2 -translate-y-1/2 transition-[left] duration-700 ease-out" style={{ left: `calc(${pct}% - ${pct > 90 ? 44 : 0}px)` }}>
                <div className="relative flex items-center">
                  <Wind size={16} aria-hidden className={clsx('absolute -left-5 text-white/60', pct > 0 && 'animate-pulse')} />
                  <Avatar look={roster[id]?.look ?? UNKNOWN_LOOK} size={big ? 48 : 36} ring={id === me} />
                  {place && <span className="ml-1 rounded-full bg-gold px-1.5 text-xs font-bold text-black">#{place}</span>}
                </div>
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function NitroPlayer({ view, client }: ModePlayerProps) {
  const priv = view.priv as NitroPriv | null;
  const pub = view.pub as NitroPub | null;
  if (!priv || !pub) return <Waiting title="Starting engines…" />;
  const powerLabel = { nitro: 'nitro', oil: 'oil slick', shield: 'shield' } as const;
  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-4">
      <Track pub={pub} roster={view.roster} me={view.me} />
      <div className="flex flex-wrap items-center gap-3">
        <StatPill>{Math.round((priv.pos / priv.track) * 100)}% of the track</StatPill>
        {priv.place && <StatPill className="bg-gold text-black">Finished #{priv.place}</StatPill>}
        {view.stats.streak >= 2 && <StatPill className="text-orange-300"><Ico icon={Flame} className="mr-1" />{view.stats.streak}{view.stats.streak >= 3 ? ', turbo' : ''}</StatPill>}
        {priv.shield && <StatPill className="text-cyan-300"><Ico icon={Shield} className="mr-1" />Shielded</StatPill>}
        {priv.oiled > 0 && <StatPill className="text-red-300"><Ico icon={Droplets} className="mr-1" />Oiled ({priv.oiled})</StatPill>}
        {priv.power ? (
          <button className="btn-primary ml-auto animate-pop" onClick={() => client.act({ type: 'use' })}>Use {powerLabel[priv.power]}</button>
        ) : (
          !priv.place && <span className="ml-auto text-sm text-white/60">Power-up in {priv.toPower} correct</span>
        )}
      </div>
      {priv.mustFinishQuestions && <p className="rounded-xl bg-cs/40 px-4 py-2 text-center font-bold">You crossed the line! Answer the last few questions to finish the assignment.</p>}
      <FeedbackGate feedback={view.feedback} question={view.question}>
        {view.question ? (
          <QuestionPanel question={view.question} onAnswer={(r) => client.answer(view.question!.id, r)} disabled={view.checking} />
        ) : priv.place ? (
          <Waiting title={`You finished #${priv.place}!`} sub="Watch the rest of the race." />
        ) : (
          <Waiting title="…" />
        )}
      </FeedbackGate>
    </div>
  );
}

export function NitroHost({ view }: ModeHostProps) {
  const pub = view.pub as NitroPub | null;
  if (!pub) return null;
  return (
    <div className="flex flex-col gap-4">
      <Track pub={pub} roster={view.roster} maxLanes={14} big />
      <Feed view={view} />
    </div>
  );
}

// ---------------------------------------------------------------------------
// Tycoon
// ---------------------------------------------------------------------------
export function TycoonPlayer({ view, client }: ModePlayerProps) {
  const priv = view.priv as TycoonPriv | null;
  const pub = view.pub as TycoonPub | null;
  useNow(200);
  if (!priv) return <Waiting title="Building your factory…" />;
  const cash = priv.cash + (priv.rate * Math.max(0, client.now() - priv.asOf)) / 1000;
  return (
    <div className="mx-auto grid w-full max-w-6xl gap-6 lg:grid-cols-[1fr_360px]">
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-4 rounded-xl border-2 border-cs-soft/50 bg-cs-deep/50 p-4">
          <div>
            <p className="text-sm font-bold text-cs-soft">Cash</p>
            <p className="text-4xl font-bold tabular-nums">{money(cash)}</p>
          </div>
          <StatPill>+{money(priv.rate)}/sec</StatPill>
          <StatPill>+{money(priv.answerValue)} per answer</StatPill>
          {priv.goal && <StatPill>{Math.min(priv.answered, priv.goal)} / {priv.goal} questions</StatPill>}
        </div>
        <FeedbackGate feedback={view.feedback} question={view.question}>
          {view.question ? (
            <QuestionPanel question={view.question} onAnswer={(r) => client.answer(view.question!.id, r)} disabled={view.checking} />
          ) : (
            <Waiting title="…" />
          )}
        </FeedbackGate>
      </div>
      <aside className="flex flex-col gap-3">
        <div className="rounded-xl border-2 border-white/15 bg-black/50 p-3">
          <h3 className="mb-2 text-sm font-bold text-white/60">Machines</h3>
          <button
            onClick={() => client.act({ type: 'upgrade' })}
            disabled={cash < priv.upgradeCost}
            className="mb-2 flex w-full items-center gap-3 rounded-xl border-2 border-gold/50 bg-yellow-950/40 px-3 py-2 text-left disabled:opacity-40"
          >
            <Brain size={24} aria-hidden className="shrink-0" />
            <span className="flex-1"><b>Smarter answers</b><br /><span className="text-xs text-white/70">Answer value ×1.85</span></span>
            <span className="font-bold text-gold">{money(priv.upgradeCost)}</span>
          </button>
          {priv.machines.map((m, i) => (
            <button
              key={m.name}
              onClick={() => client.act({ type: 'buy', machine: i })}
              disabled={cash < m.cost}
              className="mb-2 flex w-full items-center gap-3 rounded-xl border-2 border-white/15 bg-white/5 px-3 py-2 text-left transition hover:border-cs-soft disabled:opacity-40 disabled:hover:border-white/15"
            >
              {(() => { const I = MACHINE_ICONS[i] ?? Factory; return <I size={24} aria-hidden className="shrink-0" />; })()}
              <span className="flex-1">
                <b>{m.name}</b> {m.owned > 0 && <span className="text-cs-soft">×{m.owned}</span>}
                <br />
                <span className="text-xs text-white/70">+{money(m.rate)}/sec each</span>
              </span>
              <span className="font-bold">{money(m.cost)}</span>
            </button>
          ))}
        </div>
        {pub && <Leaderboard rows={pub.board.map(([id, c]) => ({ id, label: money(c) }))} roster={view.roster} me={view.me} title="Richest tycoons" icon={<Coins size={16} className="text-amber-300" aria-hidden />} />}
      </aside>
    </div>
  );
}

export function TycoonHost({ view }: ModeHostProps) {
  const pub = view.pub as TycoonPub | null;
  return (
    <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
      <Leaderboard rows={(pub?.board ?? []).map(([id, c, r]) => ({ id, label: `${money(c)} (+${compact(r)}/s)` }))} roster={view.roster} title="Richest tycoons" big icon={<Coins size={24} className="text-amber-300" aria-hidden />} />
      <Feed view={view} />
    </div>
  );
}

// ---------------------------------------------------------------------------
// Tug of War
// ---------------------------------------------------------------------------
function Rope({ pub, roster, big = false }: { pub: TugPub; roster: Record<string, PlayerInfo>; big?: boolean }) {
  // rope -100 (A wins, left) … +100 (B wins, right). Flag position:
  const flag = 50 + pub.rope / 2;
  return (
    <div className="rounded-xl border border-white/20 bg-gradient-to-b from-sky-900/60 to-emerald-900/60 p-4">
      <div className="flex items-center justify-between text-sm font-bold sm:text-lg">
        <span style={{ color: TEAM_COLORS.A }}>{TEAM_NAMES.A} ({pub.teams.A.length})</span>
        <span style={{ color: TEAM_COLORS.B }}>{TEAM_NAMES.B} ({pub.teams.B.length})</span>
      </div>
      <div className={clsx('relative mt-4', big ? 'h-28' : 'h-20')}>
        <div className="absolute inset-y-0 left-[0%] w-1 bg-white/40" />
        <div className="absolute inset-y-0 right-[0%] w-1 bg-white/40" />
        <div className="absolute inset-y-0 left-1/2 w-0.5 -translate-x-1/2 bg-white/20" />
        <div className="absolute left-0 right-0 top-1/2 h-3 -translate-y-1/2 rounded-full bg-[repeating-linear-gradient(45deg,#c8a165_0_8px,#8a6a3a_8px_16px)]" />
        <div className="absolute top-1/2 -translate-x-1/2 -translate-y-full text-4xl transition-[left] duration-500 ease-out" style={{ left: `${flag}%` }} aria-label="Flag"><Flag size={36} aria-hidden fill="currentColor" /></div>
        <div className="absolute bottom-0 left-2 flex -space-x-3">
          {pub.teams.A.slice(0, big ? 12 : 6).map((id) => <Avatar key={id} look={roster[id]?.look ?? UNKNOWN_LOOK} size={big ? 44 : 32} />)}
        </div>
        <div className="absolute bottom-0 right-2 flex -space-x-3">
          {pub.teams.B.slice(0, big ? 12 : 6).map((id) => <Avatar key={id} look={roster[id]?.look ?? UNKNOWN_LOOK} size={big ? 44 : 32} />)}
        </div>
      </div>
      <div className="mt-3 flex justify-between text-xs text-white/70 sm:text-sm">
        <span>{pub.pulls.A} pulls{pub.mvp.A && `, MVP ${roster[pub.mvp.A[0]]?.name ?? ''}`}</span>
        <span>{pub.pulls.B} pulls{pub.mvp.B && `, MVP ${roster[pub.mvp.B[0]]?.name ?? ''}`}</span>
      </div>
    </div>
  );
}

export function TugPlayer({ view, client }: ModePlayerProps) {
  const priv = view.priv as TugPriv | null;
  const pub = view.pub as TugPub | null;
  if (!priv || !pub) return <Waiting title="Picking teams…" />;
  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-4">
      <p className="text-center text-xl font-bold" style={{ color: TEAM_COLORS[priv.team] }}>You’re on {TEAM_NAMES[priv.team]}! Pull {priv.team === 'A' ? 'left' : 'right'}</p>
      <Rope pub={pub} roster={view.roster} />
      <div className="flex gap-3"><StatPill>Your pulls: {priv.pulls}</StatPill>{view.stats.streak >= 3 && <StatPill className="text-orange-300">Power pull</StatPill>}</div>
      <FeedbackGate feedback={view.feedback} question={view.question}>
        {view.question ? (
          <QuestionPanel question={view.question} onAnswer={(r) => client.answer(view.question!.id, r)} disabled={view.checking} />
        ) : pub.winner ? (
          <Waiting title={pub.winner === priv.team ? 'Your team won!' : 'So close!'} />
        ) : (
          <Waiting title="…" />
        )}
      </FeedbackGate>
    </div>
  );
}

export function TugHost({ view }: ModeHostProps) {
  const pub = view.pub as TugPub | null;
  if (!pub) return null;
  return (
    <div className="flex flex-col gap-6">
      <Rope pub={pub} roster={view.roster} big />
      <div className="grid gap-4 sm:grid-cols-2">
        {(['A', 'B'] as const).map((side) => (
          <div key={side} className="rounded-xl border-2 p-3" style={{ borderColor: TEAM_COLORS[side] }}>
            <h3 className="mb-2 font-bold" style={{ color: TEAM_COLORS[side] }}>{TEAM_NAMES[side]}</h3>
            <div className="flex flex-wrap gap-2">
              {pub.teams[side].map((id) => <PlayerChip key={id} roster={view.roster} id={id} size={24} className="rounded-full bg-black/40 py-0.5 pl-0.5 pr-2 text-sm" />)}
            </div>
          </div>
        ))}
      </div>
      <Feed view={view} />
    </div>
  );
}
