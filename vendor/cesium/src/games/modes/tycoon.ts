import type { ModeCtx, ModeModule } from '../engine/types';
import { money } from '@/lib/format';
import { goalAnswers, nameOf, standingsFrom } from './util';

/** Tycoon: answers earn cash; machines earn cash every second. Biggest fortune wins. */
export const MACHINES = [
  { name: 'Lemonade Stand', base: 40, rate: 1 },
  { name: 'Bakery', base: 250, rate: 5 },
  { name: 'Robot Arm', base: 1_400, rate: 24 },
  { name: 'Assembly Line', base: 8_000, rate: 110 },
  { name: 'Chip Fab', base: 45_000, rate: 520 },
  { name: 'Fusion Reactor', base: 260_000, rate: 2_600 },
] as const;

export interface TycoonState {
  cash: Record<string, number>;
  asOf: Record<string, number>;
  owned: Record<string, number[]>;
  clickLvl: Record<string, number>;
  milestones: Record<string, number>;
}
export interface TycoonPub {
  board: [string, number, number][]; // id, cash, rate
}
export interface TycoonPriv {
  cash: number;
  asOf: number;
  rate: number;
  answerValue: number;
  upgradeCost: number;
  machines: { name: string; owned: number; cost: number; rate: number }[];
  answered: number;
  goal: number | null;
}
export type TycoonAction = { type: 'buy'; machine: number } | { type: 'upgrade' };

const cost = (i: number, owned: number) => Math.round(MACHINES[i]!.base * Math.pow(1.15, owned));
const answerValue = (lvl: number) => Math.round(12 * Math.pow(1.85, lvl));
const upgradeCost = (lvl: number) => Math.round(30 * Math.pow(2.4, lvl));

function rate(s: TycoonState, pid: string): number {
  const o = s.owned[pid] ?? [];
  return MACHINES.reduce((sum, m, i) => sum + m.rate * (o[i] ?? 0), 0);
}

/** Bring a player's cash up to `now` (machines earn continuously). */
function settle(s: TycoonState, pid: string, now: number) {
  const dt = Math.max(0, now - (s.asOf[pid] ?? now)) / 1000;
  s.cash[pid] = (s.cash[pid] ?? 0) + rate(s, pid) * dt;
  s.asOf[pid] = now;
}

function current(s: TycoonState, pid: string, now: number): number {
  const dt = Math.max(0, now - (s.asOf[pid] ?? now)) / 1000;
  return (s.cash[pid] ?? 0) + rate(s, pid) * dt;
}

function checkMilestone(s: TycoonState, pid: string, ctx: ModeCtx) {
  const c = current(s, pid, ctx.now);
  const marks = [1_000, 10_000, 100_000, 1_000_000, 10_000_000];
  const reached = marks.filter((m) => c >= m).length;
  if (reached > (s.milestones[pid] ?? 0)) {
    s.milestones[pid] = reached;
    if (reached >= 2) ctx.feed(`${nameOf(ctx, pid)} passed ${money(marks[reached - 1]!)}`);
  }
}

export const tycoon: ModeModule<TycoonState, TycoonPub, TycoonPriv, TycoonAction> = {
  id: 'tycoon',
  flow: 'personal',
  init: () => ({ cash: {}, asOf: {}, owned: {}, clickLvl: {}, milestones: {} }),
  addPlayer: (s, pid, ctx) => {
    s.cash[pid] ??= 0;
    s.asOf[pid] ??= ctx.now;
    s.owned[pid] ??= MACHINES.map(() => 0);
    s.clickLvl[pid] ??= 0;
    s.milestones[pid] ??= 0;
  },
  onAnswer: (s, pid, correct, ctx) => {
    if (!correct) return 'Machine jam!';
    settle(s, pid, ctx.now);
    const gain = Math.round(answerValue(s.clickLvl[pid] ?? 0) * (1 + 0.1 * Math.min(ctx.streak - 1, 10)));
    s.cash[pid]! += gain;
    checkMilestone(s, pid, ctx);
    return `+${money(gain)}`;
  },
  onAction: (s, pid, a, ctx) => {
    settle(s, pid, ctx.now);
    if (a.type === 'buy') {
      const i = Math.floor(Number(a.machine));
      if (!(i >= 0 && i < MACHINES.length)) return;
      const owned = s.owned[pid]![i] ?? 0;
      const c = cost(i, owned);
      if (s.cash[pid]! < c) return;
      s.cash[pid]! -= c;
      s.owned[pid]![i] = owned + 1;
    } else if (a.type === 'upgrade') {
      const c = upgradeCost(s.clickLvl[pid] ?? 0);
      if (s.cash[pid]! < c) return;
      s.cash[pid]! -= c;
      s.clickLvl[pid] = (s.clickLvl[pid] ?? 0) + 1;
    }
  },
  botAct: (s, pid, ctx) => {
    if (ctx.rng() > 0.02) return;
    const c = current(s, pid, ctx.now);
    for (let i = MACHINES.length - 1; i >= 0; i--) {
      if (c >= cost(i, s.owned[pid]![i] ?? 0)) {
        tycoon.onAction!(s, pid, { type: 'buy', machine: i }, ctx);
        return;
      }
    }
  },
  tick: (s, ctx) => {
    let changed = false;
    for (const pid of Object.keys(s.cash)) {
      const before = s.milestones[pid] ?? 0;
      checkMilestone(s, pid, ctx);
      if ((s.milestones[pid] ?? 0) !== before) changed = true;
    }
    return changed;
  },
  isOver: (_s, ctx) => {
    if (!ctx.humanId) return false;
    const h = ctx.players.get(ctx.humanId);
    return !!h && h.stats.answered >= goalAnswers(ctx, 15);
  },
  pub: (s, ctx) => ({
    board: Object.keys(s.cash)
      .map((id) => [id, Math.round(current(s, id, ctx.now)), rate(s, id)] as [string, number, number])
      .sort((a, b) => b[1] - a[1])
      .slice(0, 10),
  }),
  priv: (s, pid, ctx) => {
    const lvl = s.clickLvl[pid] ?? 0;
    return {
      cash: s.cash[pid] ?? 0,
      asOf: s.asOf[pid] ?? ctx.now,
      rate: rate(s, pid),
      answerValue: answerValue(lvl),
      upgradeCost: upgradeCost(lvl),
      machines: MACHINES.map((m, i) => ({ name: m.name, owned: s.owned[pid]?.[i] ?? 0, cost: cost(i, s.owned[pid]?.[i] ?? 0), rate: m.rate })),
      answered: ctx.players.get(pid)?.stats.answered ?? 0,
      goal: ctx.humanId ? goalAnswers(ctx, 15) : null,
    };
  },
  standings: (s, ctx) => {
    const now: Record<string, number> = {};
    for (const id of Object.keys(s.cash)) now[id] = Math.round(current(s, id, ctx.now));
    return standingsFrom(now, money);
  },
};
