import { useEffect, useRef, useState, useSyncExternalStore, type FormEvent, type ReactNode } from 'react';
import clsx from 'clsx';
import type { GameClient } from '../engine/player';
import type { AnswerResponse, Feedback, PlayerInfo, PlayerView, PublicQuestion, Standing } from '../engine/types';
import { Avatar } from '@/features/avatar/Avatar';
import { modeInfo } from '../catalog';
import { UNKNOWN_LOOK } from '@/lib/useProfiles';
import { Check, Circle, Diamond, Pentagon, Square, Star, Timer, Triangle, X } from 'lucide-react';
import { Ico, ModeIcon } from '@/components/icons';

export const CHOICE_COLORS = ['#e0457b', '#3b7dd8', '#e6a400', '#16a34a', '#f0502f', '#f97316'];
const CHOICE_SHAPES = [Triangle, Diamond, Circle, Square, Star, Pentagon];

export function useGameView(client: GameClient): PlayerView {
  return useSyncExternalStore(client.subscribe, client.getView, client.getView);
}

/** Re-renders on an interval; returns Date.now(). */
export function useNow(ms = 250): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), ms);
    return () => window.clearInterval(t);
  }, [ms]);
  return now;
}

/** requestAnimationFrame clock for smooth animation. */
export function useFrame(active = true): number {
  const [t, setT] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    let raf = 0;
    const loop = () => {
      setT(Date.now());
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [active]);
  return t;
}

export function formatClock(ms: number): string {
  const s = Math.max(0, Math.ceil(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

export function GameTimer({ endsAt, client, className }: { endsAt: number | null; client: Pick<GameClient, 'now'>; className?: string }) {
  useNow(500);
  if (!endsAt) return null;
  const left = endsAt - client.now();
  return (
    <span className={clsx('rounded-full bg-black/50 px-3 py-1 text-lg font-bold tabular-nums', left < 30_000 && 'text-red-300 animate-pulse', className)} aria-label="Time left">
      <Ico icon={Timer} className="mr-1" />{formatClock(left)}
    </span>
  );
}

export function nameFor(roster: Record<string, PlayerInfo>, id: string): string {
  return roster[id]?.name ?? 'Player';
}

export function PlayerChip({ roster, id, size = 28, me, className }: { roster: Record<string, PlayerInfo>; id: string; size?: number; me?: string; className?: string }) {
  const p = roster[id];
  return (
    <span className={clsx('inline-flex min-w-0 items-center gap-2', className)}>
      <Avatar look={p?.look ?? UNKNOWN_LOOK} size={size} />
      <span className={clsx('truncate', id === me && 'font-bold text-cs-soft')}>{p?.name ?? 'Player'}{id === me && ' (you)'}</span>
    </span>
  );
}

/**
 * Blooket-style standings: big rows with a rank badge, avatar, name and score.
 * Rows slide to their new place when the order changes.
 */
export function Leaderboard({
  rows, roster, me, title = 'Leaderboard', max = 10, className, icon, big = false,
}: {
  rows: { id: string; label: string }[]; roster: Record<string, PlayerInfo>; me?: string; title?: string; max?: number; className?: string;
  /** small icon shown before every score (gold, cash, land…) */
  icon?: ReactNode;
  /** projector size for the host screen */
  big?: boolean;
}) {
  const shown = rows.slice(0, max);
  const myIndex = me ? rows.findIndex((r) => r.id === me) : -1;
  const list = myIndex >= max ? [...shown, rows[myIndex]!] : shown;
  const rowH = big ? 64 : 46;
  const gap = big ? 8 : 6;
  return (
    <div className={clsx('rounded-xl border border-white/10 bg-black/60 p-3', className)}>
      <h3 className={clsx('mb-3 px-1 font-semibold text-white/70', big ? 'text-xl' : 'text-sm')}>{title}</h3>
      <ol className="relative" style={{ height: list.length ? list.length * (rowH + gap) - gap : 0 }}>
        {list.map((r, i) => {
          const rank = i < shown.length ? i + 1 : myIndex + 1;
          const p = roster[r.id];
          return (
            <li
              key={r.id}
              className={clsx(
                'absolute inset-x-0 flex items-center gap-3 rounded-lg px-2.5 transition-transform duration-500 ease-out',
                r.id === me ? 'bg-cs text-white' : 'bg-white/[0.07]',
              )}
              style={{ height: rowH, transform: `translateY(${i * (rowH + gap)}px)` }}
            >
              <span
                className={clsx(
                  'flex shrink-0 items-center justify-center rounded-md font-bold tabular-nums',
                  big ? 'h-10 w-10 text-xl' : 'h-7 w-7 text-sm',
                  rank === 1 ? 'bg-amber-400 text-amber-950' : rank === 2 ? 'bg-slate-300 text-slate-900' : rank === 3 ? 'bg-orange-700 text-white' : 'bg-white/10 text-white/80',
                )}
              >
                {rank}
              </span>
              <Avatar look={p?.look ?? UNKNOWN_LOOK} size={big ? 48 : 34} />
              <span className={clsx('min-w-0 flex-1 truncate font-semibold', big ? 'text-2xl' : 'text-base')}>
                {p?.name ?? 'Player'}{r.id === me && ' (you)'}
              </span>
              <span className={clsx('flex shrink-0 items-center gap-1.5 font-bold tabular-nums', big ? 'text-2xl' : 'text-base')}>
                {icon}
                {r.label}
              </span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

/** How long a wrong answer locks you out before the next question. */
export const MISS_LOCKOUT_MS = 5000;

/**
 * Shows the right/wrong card after each answer, then the children.
 * Right answers continue on their own (or with a tap). A wrong answer shows the
 * correct one and locks you out for 5 seconds, then moves to the next question.
 */
export function FeedbackGate({ feedback, question, children }: { feedback: Feedback | null; question?: PublicQuestion | null; children: ReactNode }) {
  const [showing, setShowing] = useState<{ fb: Feedback; until: number } | null>(null);
  const last = useRef<Feedback | null>(null);
  // remember questions we've shown so the card can name the right answer after the view moves on
  const cache = useRef(new Map<string, PublicQuestion>());
  if (question) cache.current.set(question.id, question);
  useEffect(() => {
    if (!feedback || feedback === last.current) return;
    last.current = feedback;
    const ms = feedback.correct ? 1100 : MISS_LOCKOUT_MS;
    setShowing({ fb: feedback, until: Date.now() + ms });
    const t = window.setTimeout(() => setShowing(null), ms);
    return () => window.clearTimeout(t);
  }, [feedback]);
  if (showing) {
    return (
      <FeedbackCard
        fb={showing.fb}
        question={cache.current.get(showing.fb.qid) ?? null}
        lockedUntil={showing.fb.correct ? null : showing.until}
        onSkip={showing.fb.correct ? () => setShowing(null) : undefined}
      />
    );
  }
  return <>{children}</>;
}

function Countdown({ until }: { until: number }) {
  useNow(200);
  const left = Math.max(0, Math.ceil((until - Date.now()) / 1000));
  return <span className="text-lg font-semibold tabular-nums">Next question in {left}</span>;
}

export function FeedbackCard({ fb, question, onSkip, lockedUntil }: { fb: Feedback; question?: PublicQuestion | null; onSkip?: () => void; lockedUntil?: number | null }) {
  const answerText =
    fb.accepted_answers && fb.accepted_answers.length
      ? fb.accepted_answers[0]
      : fb.correct_choices && question && question.kind !== 'typed'
        ? fb.correct_choices.map((i) => question.choices[i]).filter(Boolean).join(' / ')
        : null;
  return (
    <button
      onClick={onSkip}
      disabled={!onSkip}
      className={clsx(
        'flex min-h-[320px] w-full flex-col items-center justify-center gap-3 rounded-xl border-2 p-6 text-center animate-pop disabled:cursor-default',
        fb.correct ? 'border-green-400 bg-green-600/90' : 'border-red-400 bg-red-600/90 animate-shake',
      )}
      aria-live="assertive"
    >
      {fb.correct ? <Check size={72} aria-hidden strokeWidth={2.5} /> : <X size={72} aria-hidden strokeWidth={2.5} />}
      <span className="text-4xl font-bold">{fb.correct ? 'Correct!' : 'Not quite'}</span>
      {fb.reward && <span className="rounded-full bg-black/30 px-4 py-1 text-xl font-bold">{fb.reward}</span>}
      {fb.correct && fb.streak >= 3 && <span className="text-lg font-bold">{fb.streak} in a row</span>}
      {!fb.correct && answerText && <span className="text-xl">Answer: <b>{answerText}</b></span>}
      {fb.explanation && <span className="max-w-xl text-base opacity-90">{fb.explanation}</span>}
      {lockedUntil ? <Countdown until={lockedUntil} /> : onSkip && <span className="mt-2 text-sm opacity-70">tap to continue</span>}
    </button>
  );
}

/** A question with big colored answer buttons (or a text box for typed answers). */
export function QuestionPanel({
  question, onAnswer, disabled, className, reveal, compact = false, selected,
}: {
  question: PublicQuestion;
  onAnswer: (r: AnswerResponse) => void;
  disabled?: boolean;
  className?: string;
  /** Head2Head reveal: highlight correct choices */
  reveal?: number[] | null;
  compact?: boolean;
  selected?: number | null;
}) {
  const [text, setText] = useState('');
  useEffect(() => setText(''), [question.id]);

  useEffect(() => {
    if (question.kind === 'typed' || disabled) return;
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA')) return;
      const n = Number(e.key);
      if (n >= 1 && n <= question.choices.length) onAnswer({ choice: n - 1 });
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [question, disabled, onAnswer]);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!text.trim() || disabled) return;
    onAnswer({ text: text.trim() });
  }

  return (
    <div className={clsx('flex flex-col gap-4', className)}>
      <div className={clsx('rounded-xl border border-white/20 bg-black/60 text-center', compact ? 'p-4' : 'p-6 sm:p-8')}>
        {question.image_url && (
          <img src={question.image_url} alt="" className="mx-auto mb-4 max-h-56 rounded-xl object-contain" loading="eager" />
        )}
        <p data-testid="question-prompt" className={clsx('whitespace-pre-wrap break-words font-bold', compact ? 'text-xl' : 'text-2xl sm:text-3xl')}>{question.prompt}</p>
      </div>
      {question.kind === 'typed' ? (
        <form onSubmit={submit} className="flex flex-col gap-3 sm:flex-row">
          <input
            className="field flex-1 py-4 text-2xl"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Type your answer…"
            maxLength={200}
            disabled={disabled}
            autoFocus
            autoComplete="off"
            aria-label="Your answer"
          />
          <button className="btn-primary px-8 py-4 text-xl" disabled={disabled || !text.trim()}>Submit</button>
        </form>
      ) : (
        <div className={clsx('grid gap-3', question.choices.length === 2 ? 'grid-cols-2' : 'grid-cols-1 sm:grid-cols-2')}>
          {question.choices.map((c, i) => {
            const isCorrect = reveal?.includes(i);
            return (
              <button
                key={i}
                onClick={() => onAnswer({ choice: i })}
                disabled={disabled}
                className={clsx(
                  'group relative flex items-center gap-3 rounded-xl px-5 text-left font-bold text-white transition',
                  compact ? 'min-h-[64px] py-3 text-lg' : 'min-h-[84px] py-4 text-xl sm:text-2xl',
                  !disabled && ' hover:brightness-110',
                  disabled && !reveal && 'opacity-60',
                  reveal && !isCorrect && 'opacity-30',
                  reveal && isCorrect && 'ring-4 ring-white',
                  selected === i && 'ring-4 ring-white/80',
                )}
                style={{ background: CHOICE_COLORS[i % CHOICE_COLORS.length] }}
              >
                {(() => { const Shape = CHOICE_SHAPES[i % CHOICE_SHAPES.length]!; return <Shape size={22} aria-hidden fill="currentColor" strokeWidth={0} className="shrink-0 opacity-80" />; })()}
                <span className="flex-1 break-words">{c}</span>
                <span className="hidden text-sm opacity-60 sm:inline" aria-hidden>{i + 1}</span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

/** Top bar for game screens. */
export function GameBar({ mode, children, onLeave, title }: { mode: string; children?: ReactNode; onLeave?: () => void; title?: string }) {
  const m = modeInfo(mode);
  return (
    <header className="sticky top-0 z-20 flex flex-wrap items-center gap-3 border-b-2 border-white/10 px-3 py-2 sm:px-5" style={{ background: '#000', boxShadow: `inset 0 -3px 0 ${m.color}` }}>
      <ModeIcon mode={mode} size={24} />
      <div className="min-w-0 flex-1">
        <p className="truncate text-lg font-bold leading-tight">{m.name}</p>
        {title && <p className="truncate text-xs text-white/70">{title}</p>}
      </div>
      {children}
      {onLeave && (
        <button className="rounded-lg border-2 border-white/40 px-3 py-1 text-sm font-bold hover:bg-white/10" onClick={onLeave}>
          Leave
        </button>
      )}
    </header>
  );
}

export function StatPill({ children, className, title }: { children: ReactNode; className?: string; title?: string }) {
  return <span title={title} className={clsx('rounded-full bg-black/50 px-3 py-1 font-bold tabular-nums', className)}>{children}</span>;
}

/** Final standings podium (top 3 on blocks + list). */
export function Podium({ standings, roster, me, children }: { standings: Standing[]; roster: Record<string, PlayerInfo>; me?: string; children?: ReactNode }) {
  const top3 = standings.slice(0, 3);
  const order = [top3[1], top3[0], top3[2]];
  const heights = ['h-28', 'h-40', 'h-20'];
  const places = ['2', '1', '3'];
  const myRank = me ? standings.findIndex((s) => s.id === me) + 1 : 0;
  return (
    <div className="mx-auto flex max-w-3xl flex-col items-center px-4 py-8 text-center">
      <h2 className="text-4xl font-bold sm:text-5xl">Game over!</h2>
      {myRank > 0 && <p className="mt-2 text-2xl">You placed <b className="text-cs-soft">#{myRank}</b> of {standings.length}</p>}
      <div className="mt-10 flex items-end justify-center gap-3 sm:gap-6">
        {order.map((s, i) =>
          s ? (
            <div key={s.id} className="flex w-28 flex-col items-center sm:w-36">
              <Avatar look={roster[s.id]?.look ?? UNKNOWN_LOOK} size={i === 1 ? 92 : 72} ring />
              <p className="mt-2 w-full truncate font-bold">{roster[s.id]?.name ?? 'Player'}</p>
              <p className="text-sm text-white/70">{s.label}</p>
              <div className={clsx('mt-2 flex w-full items-start justify-center rounded-t-xl pt-2 text-3xl font-bold text-black/70', heights[i], i === 1 ? 'bg-gold/80' : i === 0 ? 'bg-slate-300/70' : 'bg-amber-700/70')}>{places[i]}</div>
            </div>
          ) : (
            <div key={i} className="w-28 sm:w-36" />
          ),
        )}
      </div>
      {standings.length > 3 && (
        <Leaderboard
          className="mt-8 w-full text-left"
          title="Everyone"
          rows={standings.map((s) => ({ id: s.id, label: s.label }))}
          roster={roster}
          me={me}
          max={30}
        />
      )}
      {children}
    </div>
  );
}

export function Waiting({ title, sub, children }: { title: string; sub?: string; children?: ReactNode }) {
  return (
    <div className="flex min-h-[calc(var(--app-h)*0.5)] flex-col items-center justify-center gap-3 px-4 text-center">
      <p className="text-3xl font-bold sm:text-4xl">{title}</p>
      {sub && <p className="max-w-lg text-lg text-white/70">{sub}</p>}
      {children}
    </div>
  );
}
