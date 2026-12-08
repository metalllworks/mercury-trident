import type { ModeModule } from '../engine/types';
import { standingsFrom } from './util';

/** Classic: every question once, points for correct answers (+ small streak bonus). */
export interface ClassicState {
  score: Record<string, number>;
}
export interface ClassicPub {
  scores: [string, number][];
}
export interface ClassicPriv {
  score: number;
  total: number;
}

export const classic: ModeModule<ClassicState, ClassicPub, ClassicPriv, never> = {
  id: 'classic',
  flow: 'personal',
  init: () => ({ score: {} }),
  addPlayer: (s, pid) => {
    s.score[pid] ??= 0;
  },
  onAnswer: (s, pid, correct, ctx) => {
    if (!correct) return;
    const gain = 100 + Math.min(ctx.streak - 1, 10) * 10;
    s.score[pid] = (s.score[pid] ?? 0) + gain;
    return `+${gain}`;
  },
  canAnswer: (_s, pid, ctx) => !ctx.allSeen(pid),
  isOver: (_s, ctx) => [...ctx.players.values()].filter((p) => !p.isBot).every((p) => ctx.allSeen(p.id)),
  pub: (s) => ({ scores: Object.entries(s.score) }),
  priv: (s, pid, ctx) => ({ score: s.score[pid] ?? 0, total: ctx.questionIds.length }),
  standings: (s) => standingsFrom(s.score, (n) => `${n.toLocaleString()} pts`),
};
