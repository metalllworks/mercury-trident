import type { ModeCtx, ModeModule } from '../engine/types';
import { pick } from '@/lib/random';
import { nameOf } from './util';

/** Nitro Race: correct answers move you forward. Streaks give turbo; every 4 correct grants a power-up. */
export type Power = 'nitro' | 'oil' | 'shield';

export interface NitroState {
  track: number;
  pos: Record<string, number>;
  finishedAt: Record<string, number | null>;
  order: string[];
  power: Record<string, Power | null>;
  shield: Record<string, boolean>;
  oiled: Record<string, number>;
  sinceP: Record<string, number>;
  startedAt: number;
}
export interface NitroPub {
  track: number;
  racers: [string, number, number | null][]; // id, position, finish place (1-based) or null
  startedAt: number;
}
export interface NitroPriv {
  pos: number;
  track: number;
  place: number | null;
  power: Power | null;
  shield: boolean;
  oiled: number;
  toPower: number;
  mustFinishQuestions: boolean;
}
export type NitroAction = { type: 'use' };

const POWER_EVERY = 4;

function trackLength(ctx: ModeCtx): number {
  const setting = Number(ctx.settings.track ?? 0);
  if (setting > 0) return setting;
  return ctx.humanId ? Math.max(ctx.questionIds.length, 12) : 20;
}

function finished(s: NitroState, pid: string) {
  return s.finishedAt[pid] !== null && s.finishedAt[pid] !== undefined;
}

function move(s: NitroState, pid: string, amount: number, ctx: ModeCtx) {
  if (finished(s, pid)) return;
  s.pos[pid] = Math.min(s.track, (s.pos[pid] ?? 0) + amount);
  if (s.pos[pid]! >= s.track) {
    s.finishedAt[pid] = ctx.now;
    s.order.push(pid);
    const place = s.order.length;
    ctx.feed(`${nameOf(ctx, pid)} finished ${place === 1 ? '1st' : place === 2 ? '2nd' : place === 3 ? '3rd' : `#${place}`}!`);
    ctx.notify(pid, place === 1 ? 'You won the race!' : `You finished #${place}!`, 'success');
  }
}

export const nitro: ModeModule<NitroState, NitroPub, NitroPriv, NitroAction> = {
  id: 'nitro',
  flow: 'personal',
  init: (ctx) => ({
    track: trackLength(ctx), pos: {}, finishedAt: {}, order: [], power: {}, shield: {}, oiled: {}, sinceP: {}, startedAt: ctx.now,
  }),
  addPlayer: (s, pid) => {
    s.pos[pid] ??= 0;
    s.finishedAt[pid] ??= null;
    s.power[pid] ??= null;
    s.shield[pid] ??= false;
    s.oiled[pid] ??= 0;
    s.sinceP[pid] ??= 0;
  },
  onAnswer: (s, pid, correct, ctx) => {
    if (finished(s, pid) || !correct) return correct ? undefined : 'Spun out!';
    let amount = ctx.streak >= 3 ? 2 : 1;
    if (s.oiled[pid]! > 0) {
      amount = amount / 2;
      s.oiled[pid]! -= 1;
    }
    move(s, pid, amount, ctx);
    s.sinceP[pid] = (s.sinceP[pid] ?? 0) + 1;
    if (s.sinceP[pid]! >= POWER_EVERY && !s.power[pid]) {
      s.sinceP[pid] = 0;
      s.power[pid] = pick<Power>(['nitro', 'nitro', 'oil', 'shield'], ctx.rng);
      return amount >= 2 ? 'Turbo, plus a power-up' : 'Power-up';
    }
    return amount >= 2 ? 'Turbo' : undefined;
  },
  onAction: (s, pid, a, ctx) => {
    if (a.type !== 'use' || !s.power[pid] || finished(s, pid)) return;
    const p = s.power[pid]!;
    s.power[pid] = null;
    if (p === 'nitro') {
      move(s, pid, 2, ctx);
      ctx.feed(`${nameOf(ctx, pid)} hit the NITRO`);
    } else if (p === 'shield') {
      s.shield[pid] = true;
    } else {
      // Oil the closest racer ahead (or the leader if you're in front)
      const mine = s.pos[pid] ?? 0;
      const ahead = Object.entries(s.pos)
        .filter(([id, x]) => id !== pid && !finished(s, id) && x >= mine)
        .sort((a, b) => a[1] - b[1]);
      const victim = ahead[0]?.[0] ?? Object.entries(s.pos).filter(([id]) => id !== pid && !finished(s, id)).sort((a, b) => b[1] - a[1])[0]?.[0];
      if (!victim) return;
      if (s.shield[victim]) {
        s.shield[victim] = false;
        ctx.notify(victim, `Your shield blocked ${nameOf(ctx, pid)}'s oil slick!`, 'success');
        ctx.notify(pid, `${nameOf(ctx, victim)}'s shield blocked your oil!`, 'info');
      } else {
        s.oiled[victim] = 2;
        ctx.notify(victim, `${nameOf(ctx, pid)} oiled you! Next 2 boosts are halved.`, 'error');
        ctx.feed(`${nameOf(ctx, pid)} oiled ${nameOf(ctx, victim)}`);
      }
      ctx.touch(victim);
    }
  },
  canAnswer: (s, pid, ctx) => !finished(s, pid) || (ctx.humanId === pid && !ctx.allSeen(pid)),
  botAct: (s, pid, ctx) => {
    if (s.power[pid] && ctx.rng() < 0.05) nitro.onAction!(s, pid, { type: 'use' }, ctx);
  },
  isOver: (s, ctx) => {
    if (ctx.humanId) return finished(s, ctx.humanId);
    const humans = [...ctx.players.values()].filter((p) => !p.isBot);
    return humans.length > 0 && humans.every((p) => finished(s, p.id));
  },
  pub: (s) => ({
    track: s.track,
    startedAt: s.startedAt,
    racers: Object.keys(s.pos).map((id) => {
      const place = s.order.indexOf(id);
      return [id, s.pos[id] ?? 0, place === -1 ? null : place + 1] as [string, number, number | null];
    }),
  }),
  priv: (s, pid, ctx) => {
    const place = s.order.indexOf(pid);
    return {
      pos: s.pos[pid] ?? 0,
      track: s.track,
      place: place === -1 ? null : place + 1,
      power: s.power[pid] ?? null,
      shield: !!s.shield[pid],
      oiled: s.oiled[pid] ?? 0,
      toPower: s.power[pid] ? 0 : POWER_EVERY - (s.sinceP[pid] ?? 0),
      mustFinishQuestions: finished(s, pid) && ctx.humanId === pid && !ctx.allSeen(pid),
    };
  },
  standings: (s) =>
    Object.keys(s.pos)
      .map((id) => {
        const place = s.order.indexOf(id);
        // finishers ranked by order, then by distance
        const score = place === -1 ? s.pos[id] ?? 0 : 10_000 - place;
        return { id, score, label: place === -1 ? `${Math.round(((s.pos[id] ?? 0) / s.track) * 100)}%` : `Finished #${place + 1}` };
      })
      .sort((a, b) => b.score - a.score),
};
