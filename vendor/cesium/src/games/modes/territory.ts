import type { ModeCtx, ModeModule } from '../engine/types';
import { nameOf, standingsFrom } from './util';

/** Territory: correct answers earn claims. Claim empty land next to yours (1) or capture a rival tile (2). */
export interface TerritoryState {
  w: number;
  h: number;
  owner: number[]; // player index or -1
  ids: string[]; // index -> player id
  claims: Record<string, number>;
  lastClaim: Record<string, number>;
}
export interface TerritoryPub {
  w: number;
  h: number;
  owner: number[];
  ids: string[];
}
export interface TerritoryPriv {
  claims: number;
  tiles: number;
  index: number;
}
export type TerritoryAction = { type: 'claim'; tile: number };

export function mapSize(players: number): { w: number; h: number } {
  const n = Math.max(80, Math.min(320, players * 9));
  const h = Math.max(8, Math.round(Math.sqrt(n / 1.6)));
  const w = Math.ceil(n / h);
  return { w, h };
}

function idx(s: TerritoryState, pid: string): number {
  let i = s.ids.indexOf(pid);
  if (i === -1) {
    s.ids.push(pid);
    i = s.ids.length - 1;
  }
  return i;
}

export function neighbors(tile: number, w: number, h: number): number[] {
  const x = tile % w;
  const y = Math.floor(tile / w);
  const out: number[] = [];
  if (x > 0) out.push(tile - 1);
  if (x < w - 1) out.push(tile + 1);
  if (y > 0) out.push(tile - w);
  if (y < h - 1) out.push(tile + w);
  return out;
}

export function claimCost(s: { owner: number[]; w: number; h: number }, me: number, tile: number): number | null {
  if (tile < 0 || tile >= s.owner.length) return null;
  const o = s.owner[tile]!;
  if (o === me) return null;
  const ownsAny = s.owner.includes(me);
  const adjacent = neighbors(tile, s.w, s.h).some((n) => s.owner[n] === me);
  if (ownsAny && !adjacent) return null;
  if (!ownsAny && o !== -1) return null; // first tile must be empty land
  return o === -1 ? 1 : 2;
}

function tilesOf(s: TerritoryState, i: number) {
  return s.owner.reduce((n, o) => n + (o === i ? 1 : 0), 0);
}

export const territory: ModeModule<TerritoryState, TerritoryPub, TerritoryPriv, TerritoryAction> = {
  id: 'territory',
  flow: 'personal',
  init: (ctx: ModeCtx) => {
    const { w, h } = mapSize(Math.max(ctx.players.size, Number(ctx.settings.expectedPlayers ?? 0)));
    return { w, h, owner: new Array(w * h).fill(-1), ids: [], claims: {}, lastClaim: {} };
  },
  addPlayer: (s, pid) => {
    idx(s, pid);
    s.claims[pid] ??= 1; // everyone starts with one claim to plant a flag
    s.lastClaim[pid] ??= 0;
  },
  onAnswer: (s, pid, correct, ctx) => {
    if (!correct) return undefined;
    const bonus = ctx.streak > 0 && ctx.streak % 3 === 0 ? 1 : 0;
    s.claims[pid] = (s.claims[pid] ?? 0) + 1 + bonus;
    return bonus ? '+2 claims (streak!)' : '+1 claim';
  },
  onAction: (s, pid, a, ctx) => {
    if (a.type !== 'claim') return;
    const me = idx(s, pid);
    const tile = Math.floor(Number(a.tile));
    const cost = claimCost(s, me, tile);
    if (cost === null || (s.claims[pid] ?? 0) < cost) return;
    const prev = s.owner[tile]!;
    s.owner[tile] = me;
    s.claims[pid]! -= cost;
    s.lastClaim[pid] = ctx.now;
    if (prev !== -1) {
      const victim = s.ids[prev]!;
      ctx.notify(victim, `${nameOf(ctx, pid)} captured one of your tiles!`, 'error');
      ctx.touch(victim);
      if (ctx.rng() < 0.25) ctx.feed(`${nameOf(ctx, pid)} captured land from ${nameOf(ctx, victim)}`);
    }
  },
  // Bots (admin test games): spend claims on a random legal tile, preferring the cheapest.
  botAct: (s, pid, ctx) => {
    if ((s.claims[pid] ?? 0) < 1 || ctx.rng() > 0.1) return;
    const me = idx(s, pid);
    const options: { tile: number; cost: number }[] = [];
    for (let t = 0; t < s.owner.length; t++) {
      const cost = claimCost(s, me, t);
      if (cost !== null && cost <= (s.claims[pid] ?? 0)) options.push({ tile: t, cost });
    }
    if (!options.length) return;
    const min = Math.min(...options.map((o) => o.cost));
    const cheap = options.filter((o) => o.cost === min);
    territory.onAction!(s, pid, { type: 'claim', tile: cheap[Math.floor(ctx.rng() * cheap.length)]!.tile }, ctx);
  },
  pub: (s) => ({ w: s.w, h: s.h, owner: s.owner, ids: s.ids }),
  priv: (s, pid) => {
    const i = s.ids.indexOf(pid);
    return { claims: s.claims[pid] ?? 0, tiles: i === -1 ? 0 : tilesOf(s, i), index: i };
  },
  standings: (s) => {
    const scores: Record<string, number> = {};
    s.ids.forEach((id, i) => (scores[id] = tilesOf(s, i)));
    return standingsFrom(scores, (n) => `${n} tiles`);
  },
};
