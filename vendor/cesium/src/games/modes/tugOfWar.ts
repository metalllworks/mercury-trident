import type { ModeModule } from '../engine/types';
import { nameOf } from './util';

/** Tug of War: two auto-balanced teams. Every correct answer pulls the rope. */
export type Side = 'A' | 'B';
export const TEAM_NAMES: Record<Side, string> = { A: 'Team Proton', B: 'Team Electron' };
export const TEAM_COLORS: Record<Side, string> = { A: '#e2361f', B: '#f08a24' };

export interface TugState {
  team: Record<string, Side>;
  rope: number; // -100 (A wins) … +100 (B wins)
  pulls: Record<string, number>;
  winner: Side | null;
  perPlayer: number;
}
export interface TugPub {
  rope: number;
  winner: Side | null;
  teams: Record<Side, string[]>;
  pulls: Record<Side, number>;
  mvp: Record<Side, [string, number] | null>;
}
export interface TugPriv {
  team: Side;
  pulls: number;
}

function size(s: TugState, side: Side) {
  return Object.values(s.team).filter((t) => t === side).length;
}

export const tugOfWar: ModeModule<TugState, TugPub, TugPriv, never> = {
  id: 'tug_of_war',
  flow: 'personal',
  init: (ctx) => ({ team: {}, rope: 0, pulls: {}, winner: null, perPlayer: Math.max(2, Number(ctx.settings.pullsPerPlayer ?? 5)) }),
  addPlayer: (s, pid, ctx) => {
    if (s.team[pid]) return;
    const a = size(s, 'A');
    const b = size(s, 'B');
    s.team[pid] = a < b ? 'A' : b < a ? 'B' : ctx.rng() < 0.5 ? 'A' : 'B';
    s.pulls[pid] = 0;
  },
  onAnswer: (s, pid, correct, ctx) => {
    if (!correct || s.winner) return correct ? undefined : 'Slipped!';
    const side = s.team[pid]!;
    // Normalized so team size doesn't matter: each team needs ~perPlayer correct answers per member.
    const strength = (100 / (Math.max(1, size(s, side)) * s.perPlayer)) * (ctx.streak >= 3 ? 1.5 : 1);
    s.rope = Math.max(-100, Math.min(100, s.rope + (side === 'A' ? -strength : strength)));
    s.pulls[pid] = (s.pulls[pid] ?? 0) + 1;
    if (Math.abs(s.rope) >= 100) {
      s.winner = s.rope < 0 ? 'A' : 'B';
      ctx.feed(`${TEAM_NAMES[s.winner]} wins! Final pull by ${nameOf(ctx, pid)}`);
    }
    return ctx.streak >= 3 ? 'Power pull' : 'Pull';
  },
  canAnswer: (s) => !s.winner,
  isOver: (s) => !!s.winner,
  pub: (s) => {
    const teams: Record<Side, string[]> = { A: [], B: [] };
    const pulls: Record<Side, number> = { A: 0, B: 0 };
    const mvp: Record<Side, [string, number] | null> = { A: null, B: null };
    for (const [id, side] of Object.entries(s.team)) {
      teams[side].push(id);
      const n = s.pulls[id] ?? 0;
      pulls[side] += n;
      if (n > 0 && (!mvp[side] || n > mvp[side]![1])) mvp[side] = [id, n];
    }
    return { rope: s.rope, winner: s.winner, teams, pulls, mvp };
  },
  priv: (s, pid) => ({ team: s.team[pid] ?? 'A', pulls: s.pulls[pid] ?? 0 }),
  standings: (s) => {
    // Winning side = whoever is ahead (or the winner); ties broken by individual pulls.
    const leader: Side = s.winner ?? (s.rope <= 0 ? 'A' : 'B');
    return Object.keys(s.team)
      .map((id) => ({
        id,
        score: (s.team[id] === leader ? 100_000 : 0) + (s.pulls[id] ?? 0),
        label: `${s.pulls[id] ?? 0} pulls`,
        team: TEAM_NAMES[s.team[id]!],
      }))
      .sort((a, b) => b.score - a.score);
  },
};
