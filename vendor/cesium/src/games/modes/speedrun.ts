import type { ModeModule } from '../engine/types';

/** Speed Run (solo): get every question right once, as fast as possible. Misses add +5s and come back. */
export interface SpeedState {
  remaining: Record<string, string[]>;
  penaltyMs: Record<string, number>;
  finishedAt: Record<string, number | null>;
  startedAt: number;
  last: Record<string, string | null>;
}
export interface SpeedPub {
  startedAt: number;
}
export interface SpeedPriv {
  remaining: number;
  total: number;
  penaltyMs: number;
  startedAt: number;
  finishedAt: number | null;
}

export const PENALTY_MS = 5000;

export function formatRun(ms: number): string {
  const s = Math.max(0, ms) / 1000;
  const m = Math.floor(s / 60);
  const rest = s - m * 60;
  return `${m}:${rest.toFixed(1).padStart(4, '0')}`;
}

export const speedrun: ModeModule<SpeedState, SpeedPub, SpeedPriv, never> = {
  id: 'speedrun',
  flow: 'personal',
  init: (ctx) => ({ remaining: {}, penaltyMs: {}, finishedAt: {}, startedAt: ctx.now, last: {} }),
  addPlayer: (s, pid, ctx) => {
    s.remaining[pid] ??= [...ctx.questionIds];
    s.penaltyMs[pid] ??= 0;
    s.finishedAt[pid] ??= null;
    s.last[pid] ??= null;
  },
  nextQuestion: (s, pid) => {
    const rem = s.remaining[pid] ?? [];
    if (rem.length === 0) return null;
    // keep order; don't repeat the same question twice in a row if there are others
    const pick = rem.length > 1 && rem[0] === s.last[pid] ? rem[1]! : rem[0]!;
    return pick;
  },
  onAnswer: (s, pid, correct, ctx) => {
    s.last[pid] = ctx.qid;
    const rem = s.remaining[pid] ?? [];
    if (correct) {
      s.remaining[pid] = rem.filter((q) => q !== ctx.qid);
      if (s.remaining[pid]!.length === 0) s.finishedAt[pid] = ctx.now;
      return undefined;
    }
    s.penaltyMs[pid] = (s.penaltyMs[pid] ?? 0) + PENALTY_MS;
    // missed question goes to the back of the line
    s.remaining[pid] = [...rem.filter((q) => q !== ctx.qid), ctx.qid];
    return '+5s';
  },
  canAnswer: (s, pid) => (s.remaining[pid]?.length ?? 0) > 0,
  isOver: (s, ctx) => [...ctx.players.values()].filter((p) => !p.isBot).every((p) => s.finishedAt[p.id] !== null),
  pub: (s) => ({ startedAt: s.startedAt }),
  priv: (s, pid, ctx) => ({
    remaining: s.remaining[pid]?.length ?? 0,
    total: ctx.questionIds.length,
    penaltyMs: s.penaltyMs[pid] ?? 0,
    startedAt: s.startedAt,
    finishedAt: s.finishedAt[pid] ?? null,
  }),
  standings: (s, ctx) =>
    Object.keys(s.remaining).map((id) => {
      const t = (s.finishedAt[id] ?? ctx.now) - s.startedAt + (s.penaltyMs[id] ?? 0);
      return { id, score: Math.max(1, Math.round(10_000_000 / Math.max(t, 1))), label: formatRun(t) };
    }),
};
