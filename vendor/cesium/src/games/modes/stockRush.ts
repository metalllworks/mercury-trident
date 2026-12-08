import type { ModeCtx, ModeModule } from '../engine/types';
import { pick, shuffle, weighted } from '@/lib/random';
import { money } from '@/lib/format';
import { nameOf, standingsFrom } from './util';

/**
 * Stock Rush: answer to pick 1 of 3 trades. HACK lets you guess a rival's secret password
 * (out of 3) to steal their cash. Twist: nobody is ever told their own password.
 */
export type Ticket =
  | { kind: 'cash'; amount: number }
  | { kind: 'mult'; x: number }
  | { kind: 'dividend'; pct: number }
  | { kind: 'upgrade' }
  | { kind: 'hack' };

type Pending =
  | null
  | { stage: 'tickets'; options: Ticket[] }
  | { stage: 'target' }
  | { stage: 'guess'; target: string; options: string[] };

export interface StockState {
  cash: Record<string, number>;
  level: Record<string, number>;
  password: Record<string, string>;
  pending: Record<string, Pending>;
  history: Record<string, number[]>;
  hacks: Record<string, number>;
  last: Record<string, StockResult | null>;
}
/** The outcome of your last turn, shown as an icon + text. `n` changes every time. */
export interface StockResult {
  kind: 'miss' | 'cash' | 'mult' | 'dividend' | 'upgrade' | 'hack_ok' | 'hack_fail' | 'info';
  text: string;
  n: number;
}
export interface StockPub {
  board: [string, number][];
}
export interface StockPriv {
  cash: number;
  level: number;
  stage: 'answer' | 'tickets' | 'target' | 'guess';
  tickets: Ticket[] | null;
  targets: { id: string; cash: number }[];
  guess: { target: string; options: string[] } | null;
  history: number[];
  last: StockResult | null;
  nextIncome: number;
}
export type StockAction =
  | { type: 'ticket'; index: number }
  | { type: 'target'; id: string }
  | { type: 'guess'; index: number }
  | { type: 'cancel' };

export const PASSWORDS = [
  'BANANA', 'ROCKET', 'PICKLE', 'NEUTRON', 'WAFFLE', 'GALAXY', 'TACO', 'PENGUIN', 'LASER', 'MANGO', 'COMET', 'NOODLE',
  'QUASAR', 'BISCUIT', 'ZEBRA', 'PHOTON', 'MUFFIN', 'TURBO', 'CACTUS', 'PIXEL', 'WALRUS', 'PRISM', 'NACHO', 'BOSON',
  'OTTER', 'MAGNET', 'PRETZEL', 'VOLCANO', 'KOALA', 'GLITCH', 'JELLY', 'ORBIT', 'SPROUT', 'TORNADO', 'YETI', 'COBALT',
  'DONUT', 'FALCON', 'IGLOO', 'LLAMA', 'MOCHA', 'NEBULA', 'PANDA', 'RADAR', 'SALSA', 'TUNDRA', 'VORTEX', 'WIZARD',
];

const income = (level: number) => Math.round(100 * Math.pow(1.45, level));

function newPassword(s: StockState, ctx: ModeCtx, avoid?: string): string {
  const used = new Set(Object.values(s.password));
  const free = PASSWORDS.filter((p) => !used.has(p) && p !== avoid);
  return pick(free.length ? free : PASSWORDS.filter((p) => p !== avoid), ctx.rng);
}

function hackTargets(s: StockState, pid: string) {
  return Object.entries(s.cash)
    .filter(([id, c]) => id !== pid && c > 0)
    .map(([id, cash]) => ({ id, cash }))
    .sort((a, b) => b.cash - a.cash);
}

function tickets(s: StockState, pid: string, ctx: ModeCtx): Ticket[] {
  const lvl = s.level[pid] ?? 0;
  const base = income(lvl);
  const canHack = hackTargets(s, pid).length > 0;
  const hasCash = (s.cash[pid] ?? 0) > 0;
  const out: Ticket[] = [{ kind: 'cash', amount: Math.round(base * (0.8 + ctx.rng() * 0.8)) }];
  while (out.length < 3) {
    const kind = weighted<Ticket['kind']>(
      [['cash', 30], ['mult', hasCash ? 10 : 0], ['dividend', hasCash ? 12 : 0], ['upgrade', 18], ['hack', canHack ? 22 : 0]],
      ctx.rng,
    );
    if (kind !== 'cash' && out.some((t) => t.kind === kind)) continue;
    if (kind === 'cash') out.push({ kind, amount: Math.round(base * (0.5 + ctx.rng() * 1.6)) });
    else if (kind === 'mult') out.push({ kind, x: ctx.rng() < 0.25 ? 2 : 1.5 });
    else if (kind === 'dividend') out.push({ kind, pct: pick([10, 15, 20], ctx.rng) });
    else if (kind === 'upgrade') out.push({ kind });
    else out.push({ kind: 'hack' });
  }
  return shuffle(out, ctx.rng);
}

function record(s: StockState, pid: string) {
  const h = s.history[pid] ?? [];
  h.push(Math.round(s.cash[pid] ?? 0));
  s.history[pid] = h.slice(-24);
}

export function ticketLabel(t: Ticket): { title: string; sub: string } {
  switch (t.kind) {
    case 'cash': return { title: `+${money(t.amount)}`, sub: 'Buy low, sell high' };
    case 'mult': return { title: `×${t.x}`, sub: 'Multiply your cash' };
    case 'dividend': return { title: `+${t.pct}%`, sub: 'Dividend payout' };
    case 'upgrade': return { title: 'Upgrade', sub: 'Bigger trades from now on' };
    case 'hack': return { title: 'Hack', sub: 'Take cash from another player' };
  }
}

let resultSeq = 0;
function say(s: StockState, pid: string, kind: StockResult['kind'], text: string) {
  s.last[pid] = { kind, text, n: ++resultSeq };
}

export const stockRush: ModeModule<StockState, StockPub, StockPriv, StockAction> = {
  id: 'stock_rush',
  flow: 'personal',
  init: () => ({ cash: {}, level: {}, password: {}, pending: {}, history: {}, hacks: {}, last: {} }),
  addPlayer: (s, pid, ctx) => {
    s.cash[pid] ??= 0;
    s.level[pid] ??= 0;
    s.password[pid] ??= newPassword(s, ctx);
    s.pending[pid] ??= null;
    s.history[pid] ??= [0];
    s.hacks[pid] ??= 0;
    s.last[pid] ??= null;
  },
  onAnswer: (s, pid, correct, ctx) => {
    if (!correct) {
      say(s, pid, 'miss', 'Wrong answer, so no trade this time.');
      return undefined;
    }
    s.pending[pid] = { stage: 'tickets', options: tickets(s, pid, ctx) };
    return undefined;
  },
  onAction: (s, pid, a, ctx) => {
    const p = s.pending[pid];
    if (!p) return;
    if (a.type === 'cancel' && (p.stage === 'target' || p.stage === 'guess')) {
      s.pending[pid] = null;
      say(s, pid, 'info', 'Hack cancelled.');
      return;
    }
    if (a.type === 'ticket' && p.stage === 'tickets') {
      const t = p.options[Math.max(0, Math.min(2, Math.floor(Number(a.index))))]!;
      const c = s.cash[pid] ?? 0;
      if (t.kind === 'hack') {
        if (hackTargets(s, pid).length === 0) {
          s.pending[pid] = null;
          say(s, pid, 'info', 'No one to hack yet.');
          return;
        }
        s.pending[pid] = { stage: 'target' };
        return;
      }
      if (t.kind === 'cash') { s.cash[pid] = c + t.amount; say(s, pid, 'cash', `+${money(t.amount)}`); }
      if (t.kind === 'mult') { s.cash[pid] = Math.round(c * t.x); say(s, pid, 'mult', `×${t.x}, now ${money(s.cash[pid]!)}`); if (t.x >= 2) ctx.feed(`${nameOf(ctx, pid)} doubled their portfolio`); }
      if (t.kind === 'dividend') { const add = Math.round((c * t.pct) / 100); s.cash[pid] = c + add; say(s, pid, 'dividend', `Dividend: +${money(add)}`); }
      if (t.kind === 'upgrade') { s.level[pid] = (s.level[pid] ?? 0) + 1; say(s, pid, 'upgrade', `Upgraded. Trades are now about ${money(income(s.level[pid]!))}`); }
      s.pending[pid] = null;
      record(s, pid);
      return;
    }
    if (a.type === 'target' && p.stage === 'target') {
      if (!hackTargets(s, pid).some((t) => t.id === a.id)) return;
      const real = s.password[a.id]!;
      const decoys = shuffle(PASSWORDS.filter((w) => w !== real), ctx.rng).slice(0, 2);
      s.pending[pid] = { stage: 'guess', target: a.id, options: shuffle([real, ...decoys], ctx.rng) };
      return;
    }
    if (a.type === 'guess' && p.stage === 'guess') {
      const choice = p.options[Math.max(0, Math.min(2, Math.floor(Number(a.index))))];
      const target = p.target;
      s.pending[pid] = null;
      if (choice === s.password[target]) {
        const tc = s.cash[target] ?? 0;
        const pct = 0.12 + ctx.rng() * 0.18;
        const amt = Math.round(tc * pct);
        s.cash[target] = tc - amt;
        s.cash[pid] = (s.cash[pid] ?? 0) + amt;
        s.hacks[pid] = (s.hacks[pid] ?? 0) + 1;
        s.password[target] = newPassword(s, ctx, s.password[target]);
        say(s, pid, 'hack_ok', `You hacked ${nameOf(ctx, target)} for ${money(amt)}`);
        ctx.notify(target, `${nameOf(ctx, pid)} hacked you and stole ${money(amt)}! Your password was changed.`, 'error');
        ctx.feed(`${nameOf(ctx, pid)} hacked ${nameOf(ctx, target)} for ${money(amt)}`);
        record(s, target);
        ctx.touch(target);
      } else {
        say(s, pid, 'hack_fail', 'Wrong password. The hack failed.');
        ctx.notify(target, `${nameOf(ctx, pid)} tried to hack you… and failed.`, 'success');
        ctx.touch(target);
      }
      record(s, pid);
    }
  },
  canAnswer: (s, pid) => !s.pending[pid],
  // Bots (admin test games): make a choice a moment after each correct answer.
  botAct: (s, pid, ctx) => {
    const p = s.pending[pid];
    if (!p || ctx.rng() > 0.08) return;
    if (p.stage === 'tickets') stockRush.onAction!(s, pid, { type: 'ticket', index: Math.floor(ctx.rng() * 3) }, ctx);
    else if (p.stage === 'target') {
      const targets = hackTargets(s, pid);
      if (targets.length) stockRush.onAction!(s, pid, { type: 'target', id: targets[Math.floor(ctx.rng() * targets.length)]!.id }, ctx);
      else s.pending[pid] = null;
    } else if (p.stage === 'guess') stockRush.onAction!(s, pid, { type: 'guess', index: Math.floor(ctx.rng() * 3) }, ctx);
  },
  pub: (s) => ({ board: Object.entries(s.cash).sort((a, b) => b[1] - a[1]).slice(0, 10) }),
  priv: (s, pid) => {
    const p = s.pending[pid];
    return {
      cash: s.cash[pid] ?? 0,
      level: s.level[pid] ?? 0,
      stage: !p ? 'answer' : p.stage === 'tickets' ? 'tickets' : p.stage,
      tickets: p?.stage === 'tickets' ? p.options : null,
      targets: p?.stage === 'target' ? hackTargets(s, pid).slice(0, 12) : [],
      // NOTE: the player's own password is never included — that's the twist.
      guess: p?.stage === 'guess' ? { target: p.target, options: p.options } : null,
      history: s.history[pid] ?? [],
      last: s.last[pid] ?? null,
      nextIncome: income(s.level[pid] ?? 0),
    };
  },
  standings: (s) => standingsFrom(s.cash, money),
};
