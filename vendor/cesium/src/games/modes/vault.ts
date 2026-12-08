import type { ModeCtx, ModeModule } from '../engine/types';
import { weighted } from '@/lib/random';
import { compact } from '@/lib/format';
import { goalAnswers, nameOf, standingsFrom } from './util';

/** Treasure Vault: answer to crack one of three vaults. Gold, multipliers, steals, swaps… or nothing. */
export type VaultOutcome =
  | { kind: 'gold'; amount: number }
  | { kind: 'boost'; pct: number }
  | { kind: 'double' }
  | { kind: 'steal'; pct: number }
  | { kind: 'swap' }
  | { kind: 'lose'; pct: number }
  | { kind: 'nothing' };

export interface VaultState {
  gold: Record<string, number>;
  correct: Record<string, number>;
  pending: Record<string, null | { stage: 'pick'; options: VaultOutcome[] } | { stage: 'target'; outcome: VaultOutcome }>;
  reveal: Record<string, null | { picked: number; options: VaultOutcome[]; text: string }>;
}
export interface VaultPub {
  board: [string, number][];
}
export interface VaultPriv {
  gold: number;
  stage: 'answer' | 'pick' | 'target';
  reveal: VaultState['reveal'][string];
  targetKind: 'steal' | 'swap' | null;
  targets: { id: string; gold: number }[];
  answered: number;
  goal: number | null;
}
export type VaultAction = { type: 'pick'; index: number } | { type: 'target'; id: string };

export function describeOutcome(o: VaultOutcome): string {
  switch (o.kind) {
    case 'gold': return `+${compact(o.amount)} gold`;
    case 'boost': return `+${o.pct}% gold`;
    case 'double': return 'Double gold!';
    case 'steal': return `Steal ${o.pct}%`;
    case 'swap': return 'Swap gold!';
    case 'lose': return `Lose ${o.pct}%`;
    case 'nothing': return 'Nothing…';
  }
}

function roll(s: VaultState, pid: string, ctx: ModeCtx): VaultOutcome {
  const gold = s.gold[pid] ?? 0;
  const base = 10 + 6 * Math.min(s.correct[pid] ?? 0, 25);
  const others = Object.entries(s.gold).filter(([id, g]) => id !== pid && g > 0);
  const richer = others.some(([, g]) => g > gold);
  const kind = weighted<VaultOutcome['kind']>(
    [
      ['gold', 42],
      ['boost', gold > 0 ? 10 : 0],
      ['double', gold > 0 ? 5 : 0],
      ['steal', others.length ? 12 : 0],
      ['swap', richer ? 3 : 0],
      ['lose', gold > 0 ? 8 : 0],
      ['nothing', 10],
    ],
    ctx.rng,
  );
  switch (kind) {
    case 'gold': return { kind, amount: Math.round(base * (0.5 + ctx.rng() * 1.5)) };
    case 'boost': return { kind, pct: [10, 25, 50][Math.floor(ctx.rng() * 3)]! };
    case 'double': return { kind };
    case 'steal': return { kind, pct: [10, 15, 25][Math.floor(ctx.rng() * 3)]! };
    case 'swap': return { kind };
    case 'lose': return { kind, pct: [10, 25][Math.floor(ctx.rng() * 2)]! };
    default: return { kind: 'nothing' };
  }
}

function apply(s: VaultState, pid: string, o: VaultOutcome, ctx: ModeCtx, target?: string): string {
  const g = s.gold[pid] ?? 0;
  switch (o.kind) {
    case 'gold': s.gold[pid] = g + o.amount; return `+${compact(o.amount)} gold`;
    case 'boost': { const add = Math.round((g * o.pct) / 100); s.gold[pid] = g + add; return `+${compact(add)} gold (${o.pct}%)`; }
    case 'double': s.gold[pid] = g * 2; return `Doubled to ${compact(g * 2)}!`;
    case 'lose': { const lost = Math.round((g * o.pct) / 100); s.gold[pid] = g - lost; return `Lost ${compact(lost)} gold`; }
    case 'nothing': return 'Empty vault!';
    case 'steal': {
      if (!target) return 'Nobody to steal from';
      const tg = s.gold[target] ?? 0;
      const amt = Math.round((tg * o.pct) / 100);
      s.gold[target] = tg - amt;
      s.gold[pid] = g + amt;
      ctx.notify(target, `${nameOf(ctx, pid)} stole ${compact(amt)} gold from you!`, 'error');
      ctx.touch(target);
      ctx.feed(`${nameOf(ctx, pid)} stole ${compact(amt)} from ${nameOf(ctx, target)}`);
      return `Stole ${compact(amt)} from ${nameOf(ctx, target)}`;
    }
    case 'swap': {
      if (!target) return 'Nobody to swap with';
      const tg = s.gold[target] ?? 0;
      s.gold[target] = g;
      s.gold[pid] = tg;
      ctx.notify(target, `${nameOf(ctx, pid)} swapped gold with you!`, 'error');
      ctx.touch(target);
      ctx.feed(`${nameOf(ctx, pid)} swapped with ${nameOf(ctx, target)}`);
      return `Swapped with ${nameOf(ctx, target)}`;
    }
  }
}

function targets(s: VaultState, pid: string, kind: 'steal' | 'swap') {
  const mine = s.gold[pid] ?? 0;
  return Object.entries(s.gold)
    .filter(([id, g]) => id !== pid && g > 0 && (kind === 'steal' || g > mine))
    .map(([id, gold]) => ({ id, gold }))
    .sort((a, b) => b.gold - a.gold);
}

export const vault: ModeModule<VaultState, VaultPub, VaultPriv, VaultAction> = {
  id: 'vault',
  flow: 'personal',
  init: () => ({ gold: {}, correct: {}, pending: {}, reveal: {} }),
  addPlayer: (s, pid) => {
    s.gold[pid] ??= 0;
    s.correct[pid] ??= 0;
    s.pending[pid] ??= null;
    s.reveal[pid] ??= null;
  },
  onAnswer: (s, pid, correct, ctx) => {
    s.reveal[pid] = null;
    if (!correct) return;
    s.correct[pid] = (s.correct[pid] ?? 0) + 1;
    s.pending[pid] = { stage: 'pick', options: [roll(s, pid, ctx), roll(s, pid, ctx), roll(s, pid, ctx)] };
    return undefined;
  },
  onAction: (s, pid, a, ctx) => {
    const p = s.pending[pid];
    if (!p) return;
    if (a.type === 'pick' && p.stage === 'pick') {
      const idx = Math.max(0, Math.min(2, Math.floor(Number(a.index))));
      const o = p.options[idx]!;
      if (o.kind === 'steal' || o.kind === 'swap') {
        const t = targets(s, pid, o.kind);
        if (t.length === 0) {
          s.pending[pid] = null;
          s.reveal[pid] = { picked: idx, options: p.options, text: 'No one to target, so the vault was empty' };
          return;
        }
        s.pending[pid] = { stage: 'target', outcome: o };
        s.reveal[pid] = { picked: idx, options: p.options, text: describeOutcome(o) };
        return;
      }
      const text = apply(s, pid, o, ctx);
      s.pending[pid] = null;
      s.reveal[pid] = { picked: idx, options: p.options, text };
      if (o.kind === 'double') ctx.feed(`${nameOf(ctx, pid)} doubled their gold`);
    } else if (a.type === 'target' && p.stage === 'target') {
      const kind = p.outcome.kind as 'steal' | 'swap';
      if (!targets(s, pid, kind).some((t) => t.id === a.id)) return;
      const text = apply(s, pid, p.outcome, ctx, a.id);
      s.pending[pid] = null;
      s.reveal[pid] = { ...(s.reveal[pid] ?? { picked: 0, options: [] }), text };
    }
  },
  canAnswer: (s, pid) => !s.pending[pid],
  botAct: (s, pid, ctx) => {
    const p = s.pending[pid];
    if (!p) return;
    if (p.stage === 'pick') vault.onAction!(s, pid, { type: 'pick', index: Math.floor(ctx.rng() * 3) }, ctx);
    else {
      const t = targets(s, pid, p.outcome.kind as 'steal' | 'swap');
      if (t[0]) vault.onAction!(s, pid, { type: 'target', id: t[0].id }, ctx);
      else s.pending[pid] = null;
    }
  },
  isOver: (s, ctx) => {
    if (!ctx.humanId) return false;
    const human = ctx.players.get(ctx.humanId);
    return !!human && human.stats.answered >= goalAnswers(ctx, 15) && !s.pending[ctx.humanId];
  },
  pub: (s) => ({ board: Object.entries(s.gold).sort((a, b) => b[1] - a[1]).slice(0, 10) }),
  priv: (s, pid, ctx) => {
    const p = s.pending[pid];
    const kind = p?.stage === 'target' ? (p.outcome.kind as 'steal' | 'swap') : null;
    return {
      gold: s.gold[pid] ?? 0,
      stage: !p ? 'answer' : p.stage,
      reveal: s.reveal[pid] ?? null,
      targetKind: kind,
      targets: kind ? targets(s, pid, kind).slice(0, 12) : [],
      answered: ctx.players.get(pid)?.stats.answered ?? 0,
      goal: ctx.humanId ? goalAnswers(ctx, 15) : null,
    };
  },
  standings: (s) => standingsFrom(s.gold, (n) => `${compact(n)} gold`),
};
