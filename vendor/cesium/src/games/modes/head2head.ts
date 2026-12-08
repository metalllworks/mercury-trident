import type { ModeCtx, ModeModule } from '../engine/types';
import { shuffle } from '@/lib/random';
import { nameOf } from './util';

/**
 * Head2Head: everyone answers the same question at once. Correct + fast = most points.
 * After every round the bottom 5% (at least one player) are eliminated. Last one standing wins.
 */
export interface H2HAnswer {
  correct: boolean;
  ms: number;
  points: number;
}
export interface H2HState {
  phase: 'countdown' | 'question' | 'reveal' | 'done';
  round: number;
  qid: string | null;
  startedAt: number;
  endsAt: number;
  order: string[];
  qi: number;
  alive: Record<string, boolean>;
  score: Record<string, number>;
  answers: Record<string, H2HAnswer>;
  outRound: Record<string, number>;
  lastOut: string[];
  winner: string | null;
  joinedLate: Record<string, boolean>;
}
export interface H2HPub {
  phase: H2HState['phase'];
  round: number;
  qid: string | null;
  endsAt: number;
  startedAt: number;
  alive: string[];
  total: number;
  answeredCount: number;
  lastOut: string[];
  leaders: [string, number][];
  winner: string | null;
  reveal: { correct_choices: number[]; accepted_answers: string[] } | null;
  fastest: { id: string; ms: number } | null;
}
export interface H2HPriv {
  alive: boolean;
  spectator: boolean;
  answered: boolean;
  last: H2HAnswer | null;
  score: number;
  outRound: number | null;
}

const COUNTDOWN_MS = 5000;
const REVEAL_MS = 4500;
const MAX_ROUNDS = 60;

function aliveIds(s: H2HState): string[] {
  return Object.keys(s.alive).filter((id) => s.alive[id]);
}

function startQuestion(s: H2HState, ctx: ModeCtx) {
  if (s.qi >= s.order.length) {
    s.order = shuffle(ctx.questionIds, ctx.rng);
    s.qi = 0;
  }
  s.qid = s.order[s.qi++]!;
  s.round += 1;
  s.answers = {};
  s.lastOut = [];
  const limit = Math.min(30, Math.max(8, ctx.question(s.qid)?.time_limit ?? 20));
  s.phase = 'question';
  s.startedAt = ctx.now;
  s.endsAt = ctx.now + limit * 1000;
}

/** Ranks the round (worst first) and eliminates the bottom 5%. Exported for tests. */
export function eliminate(s: H2HState, ctx: ModeCtx): string[] {
  const alive = aliveIds(s);
  if (alive.length <= 1) return [];
  const k = Math.max(1, Math.ceil(alive.length * 0.05));
  const ranked = [...alive].sort((a, b) => {
    const A = s.answers[a];
    const B = s.answers[b];
    const ra = !A ? 0 : A.correct ? 2 : 1;
    const rb = !B ? 0 : B.correct ? 2 : 1;
    if (ra !== rb) return ra - rb; // no answer < wrong < right
    if (A && B && A.correct && B.correct && A.ms !== B.ms) return B.ms - A.ms; // slower first
    return (s.score[a] ?? 0) - (s.score[b] ?? 0); // tie-break: lower total score goes first
  });
  const out = ranked.slice(0, Math.min(k, alive.length - 1));
  for (const id of out) {
    s.alive[id] = false;
    s.outRound[id] = s.round;
    ctx.notify(id, `You were eliminated in round ${s.round}. Stick around and watch!`, 'error');
    ctx.touch(id);
  }
  return out;
}

export const head2head: ModeModule<H2HState, H2HPub, H2HPriv, never> = {
  id: 'head2head',
  flow: 'synced',
  init: (ctx) => ({
    phase: 'countdown', round: 0, qid: null, startedAt: ctx.now, endsAt: ctx.now + COUNTDOWN_MS,
    order: shuffle(ctx.questionIds, ctx.rng), qi: 0, alive: {}, score: {}, answers: {}, outRound: {}, lastOut: [], winner: null, joinedLate: {},
  }),
  addPlayer: (s, pid) => {
    if (pid in s.alive) return;
    const late = s.round > 0;
    s.alive[pid] = !late;
    s.score[pid] = 0;
    if (late) s.joinedLate[pid] = true;
  },
  canAnswer: (s, pid) => s.phase === 'question' && !!s.alive[pid] && !s.answers[pid],
  onSyncedAnswer: (s, pid, qid, correct, ctx) => {
    if (s.phase !== 'question' || qid !== s.qid || !s.alive[pid] || s.answers[pid]) return;
    const limit = Math.max(1, s.endsAt - s.startedAt);
    const ms = Math.max(0, ctx.elapsedMs);
    const points = correct ? Math.round(500 + 500 * Math.max(0, 1 - ms / limit)) : 0;
    s.answers[pid] = { correct, ms, points };
    s.score[pid] = (s.score[pid] ?? 0) + points;
  },
  tick: (s, ctx) => {
    if (s.phase === 'countdown' && ctx.now >= s.endsAt) {
      startQuestion(s, ctx);
      return true;
    }
    if (s.phase === 'question') {
      const alive = aliveIds(s);
      const allIn = alive.every((id) => s.answers[id]);
      if (ctx.now >= s.endsAt || (alive.length > 0 && allIn)) {
        s.lastOut = eliminate(s, ctx);
        if (s.lastOut.length) ctx.feed(`Out: ${s.lastOut.map((id) => nameOf(ctx, id)).join(', ')}`);
        s.phase = 'reveal';
        s.endsAt = ctx.now + REVEAL_MS;
        for (const id of Object.keys(s.alive)) ctx.touch(id);
        return true;
      }
      return false;
    }
    if (s.phase === 'reveal' && ctx.now >= s.endsAt) {
      const alive = aliveIds(s);
      if (alive.length <= 1 || s.round >= MAX_ROUNDS) {
        s.phase = 'done';
        s.winner = alive.length === 1 ? alive[0]! : alive.sort((a, b) => (s.score[b] ?? 0) - (s.score[a] ?? 0))[0] ?? null;
        if (s.winner) ctx.feed(`${nameOf(ctx, s.winner)} wins Head2Head!`);
        return true;
      }
      startQuestion(s, ctx);
      for (const id of Object.keys(s.alive)) ctx.touch(id);
      return true;
    }
    return false;
  },
  isOver: (s) => s.phase === 'done',
  syncedQuestion: (s) => (s.phase === 'question' && s.qid ? { qid: s.qid, startedAt: s.startedAt } : null),
  pub: (s, ctx) => {
    const key = s.phase === 'reveal' && s.qid ? ctx.key(s.qid) : undefined;
    const correctOnes = Object.entries(s.answers).filter(([, a]) => a.correct).sort((a, b) => a[1].ms - b[1].ms);
    return {
      phase: s.phase,
      round: s.round,
      qid: s.qid,
      endsAt: s.endsAt,
      startedAt: s.startedAt,
      alive: aliveIds(s),
      total: Object.keys(s.alive).length,
      answeredCount: Object.keys(s.answers).length,
      lastOut: s.lastOut,
      leaders: Object.entries(s.score).sort((a, b) => b[1] - a[1]).slice(0, 5),
      winner: s.winner,
      reveal: key ? { correct_choices: key.correct_choices, accepted_answers: key.accepted_answers } : null,
      fastest: s.phase !== 'question' && correctOnes[0] ? { id: correctOnes[0][0], ms: correctOnes[0][1].ms } : null,
    };
  },
  priv: (s, pid) => ({
    alive: !!s.alive[pid],
    spectator: !!s.joinedLate[pid],
    answered: !!s.answers[pid],
    last: s.answers[pid] ?? null,
    score: s.score[pid] ?? 0,
    outRound: s.outRound[pid] ?? null,
  }),
  standings: (s) =>
    Object.keys(s.alive)
      .map((id) => ({
        id,
        // survivors first, then by the round they lasted to, then points
        score: (s.alive[id] ? 1_000_000 : (s.outRound[id] ?? 0) * 10_000) + (s.score[id] ?? 0),
        label: s.alive[id] ? (s.winner === id ? 'Winner' : 'Still standing') : s.joinedLate[id] ? 'Spectator' : `Out in round ${s.outRound[id]}`,
        eliminated: !s.alive[id],
      }))
      .sort((a, b) => b.score - a.score),
};
