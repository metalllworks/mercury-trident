import clsx from 'clsx';
import type { GameClient } from '../engine/player';
import type { PlayerView } from '../engine/types';
import type { HostView } from '../engine/host';
import { FeedbackGate, Leaderboard, PlayerChip, QuestionPanel, StatPill, useNow, Waiting } from './common';
import type { ClassicPriv } from '../modes/classic';
import { formatRun, type SpeedPriv } from '../modes/speedrun';
import { describeOutcome, type VaultPriv, type VaultPub } from '../modes/vault';
import { ticketLabel, type StockPriv, type StockPub } from '../modes/stockRush';
import { compact, money } from '@/lib/format';
import { Banknote, Check, Flame, Gem, Lock } from 'lucide-react';
import { Ico } from '@/components/icons';
import { RevealCard, RevealIcon, stockResultLook, ticketLook, useFlash, vaultLook } from './reveal';

export interface ModePlayerProps {
  view: PlayerView;
  client: GameClient;
}
export interface ModeHostProps {
  view: HostView;
}

function AnswerArea({ view, client, children }: ModePlayerProps & { children?: React.ReactNode }) {
  return (
    <FeedbackGate feedback={view.feedback} question={view.question}>
      {children ?? (view.question ? (
        <QuestionPanel question={view.question} onAnswer={(r) => client.answer(view.question!.id, r)} disabled={view.checking} />
      ) : (
        <Waiting title="Hang tight…" />
      ))}
    </FeedbackGate>
  );
}

// ---------------------------------------------------------------------------
// Classic
// ---------------------------------------------------------------------------
export function ClassicPlayer({ view, client }: ModePlayerProps) {
  const priv = view.priv as ClassicPriv | null;
  const total = priv?.total ?? 0;
  const done = Math.min(view.stats.answered, total);
  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <StatPill>Score {priv?.score.toLocaleString() ?? 0}</StatPill>
        <StatPill><Ico icon={Check} className="mr-1" />{view.stats.correct} / {view.stats.answered}</StatPill>
        {view.stats.streak >= 2 && <StatPill className="text-orange-300"><Ico icon={Flame} className="mr-1" />{view.stats.streak}</StatPill>}
        <span className="ml-auto text-sm text-white/60">{done} / {total} answered</span>
      </div>
      <div className="h-3 overflow-hidden rounded-full bg-white/10">
        <div className="h-full bg-cs-soft transition-all" style={{ width: `${total ? (done / total) * 100 : 0}%` }} />
      </div>
      <AnswerArea view={view} client={client} />
    </div>
  );
}

// ---------------------------------------------------------------------------
// Speed Run
// ---------------------------------------------------------------------------
export function SpeedrunPlayer({ view, client }: ModePlayerProps) {
  const priv = view.priv as SpeedPriv | null;
  useNow(100);
  const elapsed = priv ? (priv.finishedAt ?? Date.now()) - priv.startedAt + priv.penaltyMs : 0;
  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <span className="rounded-xl bg-black/60 px-5 py-2 text-4xl font-bold tabular-nums">{formatRun(elapsed)}</span>
        {priv && priv.penaltyMs > 0 && <StatPill className="text-red-300">+{priv.penaltyMs / 1000}s penalty</StatPill>}
        <span className="ml-auto text-lg font-bold">{priv ? priv.total - priv.remaining : 0} / {priv?.total ?? 0} done</span>
      </div>
      <div className="h-3 overflow-hidden rounded-full bg-white/10">
        <div className="h-full bg-cyan-400 transition-all" style={{ width: `${priv ? ((priv.total - priv.remaining) / Math.max(priv.total, 1)) * 100 : 0}%` }} />
      </div>
      <AnswerArea view={view} client={client} />
    </div>
  );
}

// ---------------------------------------------------------------------------
// Treasure Vault
// ---------------------------------------------------------------------------
export function VaultPlayer({ view, client }: ModePlayerProps) {
  const priv = view.priv as VaultPriv | null;
  const pub = view.pub as VaultPub | null;
  const revealKey = priv?.reveal && priv.stage === 'answer' ? `${priv.answered}|${priv.reveal.picked}|${priv.reveal.text}` : null;
  const showReveal = useFlash(revealKey, 2200);
  if (!priv) return <Waiting title="Loading vaults…" />;
  return (
    <div className="mx-auto grid w-full max-w-6xl gap-6 lg:grid-cols-[1fr_300px]">
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <span className="rounded-xl bg-yellow-900/60 px-5 py-2 text-3xl font-bold text-gold tabular-nums"><Ico icon={Gem} size={26} className="mr-2" />{compact(priv.gold)}</span>
          {priv.goal && <StatPill>{Math.min(priv.answered, priv.goal)} / {priv.goal} questions</StatPill>}
          {view.stats.streak >= 2 && <StatPill className="text-orange-300"><Ico icon={Flame} className="mr-1" />{view.stats.streak}</StatPill>}
        </div>
        <AnswerArea view={view} client={client}>
          {showReveal && priv.reveal ? (
            <VaultReveal reveal={priv.reveal} />
          ) : priv.stage === 'pick' ? (
            <div className="flex flex-col items-center gap-6 py-6">
              <p className="text-3xl font-bold">Pick a vault</p>
              <div className="grid w-full grid-cols-3 gap-3 sm:gap-6">
                {[0, 1, 2].map((i) => (
                  <button
                    key={i}
                    onClick={() => client.act({ type: 'pick', index: i })}
                    className="flex aspect-[3/4] flex-col items-center justify-center gap-3 rounded-xl border-2 border-amber-300/70 bg-amber-700 transition hover:bg-amber-600"
                    aria-label={`Vault ${i + 1}`}
                  >
                    <Lock size={52} aria-hidden />
                    <span className="text-lg font-bold">Vault {i + 1}</span>
                  </button>
                ))}
              </div>
            </div>
          ) : priv.stage === 'target' ? (
            <div className="flex flex-col gap-4 py-4">
              {priv.reveal && (
                <div className="grid grid-cols-3 gap-3">
                  {priv.reveal.options.map((o, i) => (
                    <div key={i} className={clsx('flex flex-col items-center gap-2 rounded-xl p-3 text-center font-bold', i === priv.reveal!.picked ? 'bg-amber-700 ring-2 ring-white' : 'bg-white/10 opacity-60')}>
                      <RevealIcon look={vaultLook(o)} size="sm" />
                      {describeOutcome(o)}
                    </div>
                  ))}
                </div>
              )}
              <p className="text-center text-3xl font-bold">{priv.targetKind === 'swap' ? 'Swap gold with…' : 'Steal from…'}</p>
              <div className="grid gap-2 sm:grid-cols-2">
                {priv.targets.map((t) => (
                  <button key={t.id} onClick={() => client.act({ type: 'target', id: t.id })} className="flex items-center gap-3 rounded-xl border-2 border-white/20 bg-black/50 px-4 py-3 text-left hover:border-gold hover:bg-yellow-900/30">
                    <PlayerChip roster={view.roster} id={t.id} size={36} className="flex-1" />
                    <span className="font-bold text-gold">{compact(t.gold)}</span>
                  </button>
                ))}
              </div>
            </div>
          ) : view.question ? (
            <QuestionPanel question={view.question} onAnswer={(r) => client.answer(view.question!.id, r)} disabled={view.checking} />
          ) : (
            <Waiting title="…" />
          )}
        </AnswerArea>
      </div>
      <aside className="flex flex-col gap-4">
        {pub && <Leaderboard rows={pub.board.map(([id, g]) => ({ id, label: compact(g) }))} roster={view.roster} me={view.me} title="Most gold" icon={<Gem size={16} className="text-amber-300" aria-hidden />} />}
        <Feed view={view} />
      </aside>
    </div>
  );
}

export function Feed({ view, className }: { view: Pick<PlayerView, 'feed'>; className?: string }) {
  if (!view.feed.length) return null;
  return (
    <div className={clsx('rounded-xl border-2 border-white/15 bg-black/50 p-3', className)}>
      <h3 className="mb-2 text-sm font-bold text-white/60">Live feed</h3>
      <ul className="space-y-1 text-sm">
        {[...view.feed].reverse().slice(0, 6).map((f) => (
          <li key={f.id} className="animate-fade-up">{f.text}</li>
        ))}
      </ul>
    </div>
  );
}

export function VaultHost({ view }: ModeHostProps) {
  const pub = view.pub as VaultPub | null;
  return (
    <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
      <Leaderboard rows={(pub?.board ?? []).map(([id, g]) => ({ id, label: compact(g) }))} roster={view.roster} title="Most gold" big icon={<Gem size={24} className="text-amber-300" aria-hidden />} />
      <Feed view={view} />
    </div>
  );
}

/** Blooket-style chest reveal: every vault opens, yours is highlighted, then the result. */
function VaultReveal({ reveal }: { reveal: NonNullable<VaultPriv['reveal']> }) {
  const picked = reveal.options[reveal.picked];
  return (
    <div className="flex min-h-[320px] w-full flex-col items-center justify-center gap-6 py-4 animate-pop" role="status" aria-live="polite">
      <div className="grid w-full grid-cols-3 gap-3 sm:gap-6">
        {reveal.options.map((o, i) => (
          <div key={i} className={clsx('flex aspect-[4/3] flex-col items-center justify-center gap-3 rounded-xl p-3 text-center', i === reveal.picked ? 'bg-amber-700 ring-2 ring-white' : 'bg-white/10 opacity-50')}>
            <RevealIcon look={vaultLook(o)} size={i === reveal.picked ? 'md' : 'sm'} />
            <span className="text-base font-bold sm:text-lg">{describeOutcome(o)}</span>
          </div>
        ))}
      </div>
      <div className="flex items-center gap-4">
        {picked && <RevealIcon look={vaultLook(picked)} size="md" />}
        <p className="text-3xl font-bold">{reveal.text}</p>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Stock Rush
// ---------------------------------------------------------------------------
function Sparkline({ values, className }: { values: number[]; className?: string }) {
  if (values.length < 2) return null;
  const max = Math.max(...values, 1);
  const min = Math.min(...values, 0);
  const pts = values.map((v, i) => `${(i / (values.length - 1)) * 100},${40 - ((v - min) / Math.max(max - min, 1)) * 36 - 2}`).join(' ');
  const up = values[values.length - 1]! >= values[values.length - 2]!;
  return (
    <svg viewBox="0 0 100 40" preserveAspectRatio="none" className={className} aria-hidden>
      <polyline points={pts} fill="none" stroke={up ? '#22c55e' : '#ef4444'} strokeWidth="2.5" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

export function StockRushPlayer({ view, client }: ModePlayerProps) {
  const priv = view.priv as StockPriv | null;
  const pub = view.pub as StockPub | null;
  const resultKey = priv?.last && priv.stage === 'answer' ? `${priv.last.n}|${priv.last.text}` : null;
  const showResult = useFlash(resultKey, 1800);
  if (!priv) return <Waiting title="Opening the market…" />;
  return (
    <div className="mx-auto grid w-full max-w-6xl gap-6 lg:grid-cols-[1fr_300px]">
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-4 rounded-xl border-2 border-emerald-500/40 bg-emerald-950/50 p-4">
          <div>
            <p className="text-sm font-bold text-emerald-300">Portfolio</p>
            <p className="text-4xl font-bold tabular-nums">{money(priv.cash)}</p>
          </div>
          <Sparkline values={priv.history} className="h-14 min-w-[120px] flex-1" />
          <div className="text-right text-sm">
            <p>Level {priv.level + 1}</p>
            <p className="text-white/60">Trades ~{money(priv.nextIncome)}</p>
          </div>
        </div>
        <AnswerArea view={view} client={client}>
          {showResult && priv.last ? (
            <RevealCard look={stockResultLook(priv.last)} title={priv.last.text} />
          ) : priv.stage === 'tickets' && priv.tickets ? (
            <div className="flex flex-col items-center gap-5 py-4">
              <p className="text-3xl font-bold">Pick your trade</p>
              <div className="grid w-full gap-3 sm:grid-cols-3">
                {priv.tickets.map((t, i) => {
                  const l = ticketLabel(t);
                  return (
                    <button
                      key={i}
                      onClick={() => client.act({ type: 'ticket', index: i })}
                      className={clsx(
                        'flex min-h-[170px] flex-col items-center justify-center gap-2 rounded-xl border p-4 text-center transition',
                        t.kind === 'hack' ? 'border-red-400 bg-red-900/70 hover:bg-red-900' : 'border-emerald-400 bg-emerald-800/70 hover:bg-emerald-800',
                      )}
                    >
                      <RevealIcon look={ticketLook(t)} size="md" />
                      <span className="text-3xl font-bold">{l.title}</span>
                      <span className="text-sm text-white/80">{l.sub}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          ) : priv.stage === 'target' ? (
            <div className="flex flex-col gap-3 py-4">
              <p className="text-center text-3xl font-bold">Who do you want to hack?</p>
              <div className="grid gap-2 sm:grid-cols-2">
                {priv.targets.map((t) => (
                  <button key={t.id} onClick={() => client.act({ type: 'target', id: t.id })} className="flex items-center gap-3 rounded-xl border-2 border-white/20 bg-black/50 px-4 py-3 text-left hover:border-red-400 hover:bg-red-950/40">
                    <PlayerChip roster={view.roster} id={t.id} size={36} className="flex-1" />
                    <span className="font-bold text-emerald-300">{money(t.cash)}</span>
                  </button>
                ))}
              </div>
              <button className="btn-ghost self-center" onClick={() => client.act({ type: 'cancel' })}>Never mind</button>
            </div>
          ) : priv.stage === 'guess' && priv.guess ? (
            <div className="flex flex-col items-center gap-4 py-4 text-center">
              <p className="text-3xl font-bold">Guess {view.roster[priv.guess.target]?.name ?? 'their'}’s password</p>
              <p className="text-white/70">One of these is real. Pick wrong and the hack fails.</p>
              <div className="grid w-full gap-3 sm:grid-cols-3">
                {priv.guess.options.map((w, i) => (
                  <button key={w} onClick={() => client.act({ type: 'guess', index: i })} className="rounded-xl border border-red-400 bg-black/70 px-4 py-6 font-mono text-2xl font-bold tracking-widest text-red-200 hover:bg-red-950/50">
                    {w}
                  </button>
                ))}
              </div>
              <p className="text-sm text-white/50">(You don’t know your own password either. Nobody’s safe.)</p>
            </div>
          ) : view.question ? (
            <QuestionPanel question={view.question} onAnswer={(r) => client.answer(view.question!.id, r)} disabled={view.checking} />
          ) : (
            <Waiting title="…" />
          )}
        </AnswerArea>
      </div>
      <aside className="flex flex-col gap-4">
        {pub && <Leaderboard rows={pub.board.map(([id, c]) => ({ id, label: money(c) }))} roster={view.roster} me={view.me} title="Top traders" icon={<Banknote size={16} className="text-emerald-300" aria-hidden />} />}
        <Feed view={view} />
      </aside>
    </div>
  );
}

export function StockRushHost({ view }: ModeHostProps) {
  const pub = view.pub as StockPub | null;
  return (
    <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
      <Leaderboard rows={(pub?.board ?? []).map(([id, c]) => ({ id, label: money(c) }))} roster={view.roster} title="Top traders" big icon={<Banknote size={24} className="text-emerald-300" aria-hidden />} />
      <Feed view={view} />
    </div>
  );
}
