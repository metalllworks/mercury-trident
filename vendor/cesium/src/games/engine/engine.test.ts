import { describe, it, expect } from 'vitest';
import { GameCore } from './core';
import { checkAnswer, normalizeAnswer } from './answers';
import { QuestionScheduler } from './scheduler';
import { getModule, soloBots } from '../modes';
import { mulberry32 } from '@/lib/random';
import type { PublicQuestion, QuestionKeyData, PlayerInfo, AnswerResponse } from './types';
import { eliminate, type H2HState } from '../modes/head2head';
import { claimCost, mapSize } from '../modes/territory';

const QS: PublicQuestion[] = Array.from({ length: 6 }, (_, i) => ({
  id: `q${i}`, kind: 'mc', prompt: `Q${i}`, image_url: null, choices: ['a', 'b', 'c', 'd'], time_limit: 20,
}));
const KEYS = new Map<string, QuestionKeyData>(QS.map((q) => [q.id, { correct_choices: [1], accepted_answers: [], explanation: '' }]));
const RIGHT: AnswerResponse = { choice: 1 };
const WRONG: AnswerResponse = { choice: 0 };

const look = { color: '#e2361f', head: null, face: null, body: null, background: null };
const P = (id: string): PlayerInfo => ({ id, name: id.toUpperCase(), look });

function liveGame(mode: string, players: string[], extra: Record<string, unknown> = {}) {
  let now = 1_000_000;
  const core = new GameCore({
    module: getModule(mode), questions: QS, keys: KEYS, settings: { durationMs: 10 * 60_000, ...extra },
    rng: mulberry32(42), clock: () => now, minAnswerGapMs: 0,
  });
  players.forEach((p) => core.addPlayer(P(p)));
  core.start();
  return {
    core,
    advance(ms: number) { now += ms; core.tick(); },
    get now() { return now; },
    async answer(pid: string, right = true) {
      const q = core.currentQuestion(pid);
      if (!q) return null;
      return core.answer(pid, q.id, right ? RIGHT : WRONG);
    },
  };
}

describe('answers', () => {
  it('normalizes like the database', () => {
    expect(normalizeAnswer('  The   Mitochondria!! ')).toBe('the mitochondria');
    expect(normalizeAnswer('3.14')).toBe('3.14');
    expect(normalizeAnswer('...')).toBe('');
  });
  it('checks mc and typed', () => {
    expect(checkAnswer('mc', { correct_choices: [2], accepted_answers: [], explanation: '' }, { choice: 2 }).correct).toBe(true);
    expect(checkAnswer('mc', { correct_choices: [2], accepted_answers: [], explanation: '' }, { choice: 1 }).correct).toBe(false);
    expect(checkAnswer('typed', { correct_choices: [], accepted_answers: ['Paris'], explanation: '' }, { text: ' paris. ' }).correct).toBe(true);
    expect(checkAnswer('typed', { correct_choices: [], accepted_answers: ['Paris'], explanation: '' }, { text: '' }).correct).toBe(false);
  });
});

describe('scheduler', () => {
  it('shows every question once before repeating, never twice in a row', () => {
    const rng = mulberry32(1);
    const s = new QuestionScheduler(QS.map((q) => q.id), rng);
    const first = new Set<string>();
    for (let i = 0; i < QS.length; i++) {
      const q = s.next(rng)!;
      first.add(q);
      s.record(q, i % 2 === 0);
    }
    expect(first.size).toBe(QS.length);
    expect(s.allSeen).toBe(true);
    let last = '';
    for (let i = 0; i < 50; i++) {
      const q = s.next(rng)!;
      expect(q).not.toBe(last);
      last = q;
      s.record(q, true);
    }
  });
});

describe('core', () => {
  it('rejects stale / spoofed question ids and double answers', async () => {
    const g = liveGame('vault', ['a']);
    const r = await g.core.answer('a', 'q-not-mine', RIGHT);
    expect(r.ok).toBe(false);
    const q = g.core.currentQuestion('a')!;
    const ok = await g.core.answer('a', q.id, RIGHT);
    expect(ok.ok).toBe(true);
    expect(ok.feedback?.correct).toBe(true);
    // vault: must pick a chest before the next question
    expect(g.core.currentQuestion('a')).toBeNull();
  });

  it('snapshots and restores mid-game', async () => {
    const g = liveGame('tycoon', ['a', 'b']);
    await g.answer('a');
    const snap = g.core.snapshot();
    const core2 = new GameCore({ module: getModule('tycoon'), questions: QS, keys: KEYS, settings: { durationMs: 600_000 }, minAnswerGapMs: 0 });
    expect(core2.restore(snap)).toBe(true);
    expect(core2.players.get('a')!.stats.correct).toBe(1);
    expect(core2.standings()[0]!.id).toBe('a');
  });

  it('ends at the time limit and produces results for every human', async () => {
    const g = liveGame('tycoon', ['a', 'b', 'c']);
    await g.answer('a');
    await g.answer('b', false);
    g.advance(11 * 60_000);
    expect(g.core.phase).toBe('ended');
    const res = g.core.results();
    expect(res.map((r) => r.user_id).sort()).toEqual(['a', 'b', 'c']);
    expect(res.find((r) => r.user_id === 'a')!.rank).toBe(1);
    expect(res.find((r) => r.user_id === 'b')!.answered).toBe(1);
  });

  it('late joiners get a question immediately', () => {
    const g = liveGame('nitro', ['a']);
    g.core.addPlayer(P('late'));
    expect(g.core.currentQuestion('late')).not.toBeNull();
  });
});

describe('modes', () => {
  it('stock rush: tickets, hacking with unknown passwords', async () => {
    const g = liveGame('stock_rush', ['a', 'b']);
    // b earns cash
    await g.answer('b');
    let pb = g.core.priv('b') as { stage: string; tickets: { kind: string }[] };
    expect(pb.stage).toBe('tickets');
    const cashIdx = pb.tickets.findIndex((t) => t.kind === 'cash');
    g.core.action('b', { type: 'ticket', index: cashIdx });
    pb = g.core.priv('b') as typeof pb;
    expect(pb.stage).toBe('answer');
    const bCash = (g.core.priv('b') as { cash: number }).cash;
    expect(bCash).toBeGreaterThan(0);
    // the private view never contains your own password
    expect(JSON.stringify(g.core.priv('b'))).not.toContain((g.core.state as { password: Record<string, string> }).password.b);
    // a hacks b: keep answering until a HACK ticket shows up
    let hacked = false;
    for (let i = 0; i < 40 && !hacked; i++) {
      await g.answer('a');
      const pa = g.core.priv('a') as { stage: string; tickets: { kind: string }[] | null };
      if (pa.stage !== 'tickets') continue;
      const h = pa.tickets!.findIndex((t) => t.kind === 'hack');
      if (h === -1) { g.core.action('a', { type: 'ticket', index: 0 }); continue; }
      g.core.action('a', { type: 'ticket', index: h });
      g.core.action('a', { type: 'target', id: 'b' });
      const guess = (g.core.priv('a') as { guess: { options: string[] } }).guess;
      const real = (g.core.state as { password: Record<string, string> }).password.b;
      g.core.action('a', { type: 'guess', index: guess.options.indexOf(real) });
      hacked = true;
      expect((g.core.state as { password: Record<string, string> }).password.b).not.toBe(real);
      expect((g.core.priv('b') as { cash: number }).cash).toBeLessThan(bCash);
      expect(g.core.drainNotices('b').some((n) => n.text.includes('hacked you'))).toBe(true);
    }
    expect(hacked).toBe(true);
  });

  it('head2head: rounds, eliminations, winner', async () => {
    const players = Array.from({ length: 6 }, (_, i) => `p${i}`);
    const g = liveGame('head2head', players);
    expect(g.core.currentQuestion('p0')).toBeNull(); // countdown
    g.advance(5000);
    let rounds = 0;
    while (g.core.phase === 'playing' && rounds < 30) {
      const q = g.core.currentQuestion('p0');
      if (q) {
        rounds += 1;
        // p0 always right and fast; others right but slower; p5 never answers
        for (const [i, p] of players.entries()) {
          if (p === 'p5') continue;
          g.advance(10);
          const s = g.core.state as H2HState;
          if (s.alive[p]) await g.core.answer(p, q.id, i === 4 ? WRONG : RIGHT);
        }
      }
      g.advance(30_000);
    }
    const s = g.core.state as H2HState;
    expect(s.winner).toBe('p0');
    expect(s.outRound.p5).toBe(1); // didn't answer → out first
    expect(s.outRound.p4).toBe(2); // wrong → out next
    expect(g.core.results().find((r) => r.user_id === 'p0')!.rank).toBe(1);
  });

  it('head2head: bottom 5% means at least one, and 5% of big classes', () => {
    const s: H2HState = {
      phase: 'question', round: 1, qid: 'q0', startedAt: 0, endsAt: 0, order: [], qi: 0, alive: {}, score: {}, answers: {},
      outRound: {}, lastOut: [], winner: null, joinedLate: {},
    };
    for (let i = 0; i < 40; i++) { s.alive[`p${i}`] = true; s.answers[`p${i}`] = { correct: true, ms: i * 10, points: 1 }; }
    const ctx = { notify: () => {}, touch: () => {} } as never;
    const out = eliminate(s, ctx);
    expect(out).toEqual(['p39', 'p38']);
  });

  it('tug of war: balanced teams, normalized pull, winner', async () => {
    const g = liveGame('tug_of_war', ['a', 'b', 'c', 'd', 'e']);
    const st = g.core.state as { team: Record<string, string>; rope: number; winner: string | null };
    const sizes = Object.values(st.team).reduce((m, t) => ({ ...m, [t]: (m[t] ?? 0) + 1 }), {} as Record<string, number>);
    expect(Math.abs((sizes.A ?? 0) - (sizes.B ?? 0))).toBeLessThanOrEqual(1);
    const teamA = Object.keys(st.team).filter((p) => st.team[p] === 'A');
    for (let i = 0; i < 100 && !st.winner; i++) for (const p of teamA) await g.answer(p);
    expect(st.winner).toBe('A');
    g.advance(250);
    expect(g.core.phase).toBe('ended');
  });

  it('territory: first claim anywhere empty, then adjacency, capture costs 2', async () => {
    const g = liveGame('territory', ['a', 'b']);
    const s = g.core.state as { w: number; h: number; owner: number[]; ids: string[]; claims: Record<string, number> };
    g.core.action('a', { type: 'claim', tile: 0 });
    expect(s.owner[0]).toBe(s.ids.indexOf('a'));
    expect(claimCost(s, s.ids.indexOf('a'), 5)).toBeNull();
    await g.answer('a');
    g.core.action('a', { type: 'claim', tile: 1 });
    expect(s.owner[1]).toBe(s.ids.indexOf('a'));
    g.core.action('b', { type: 'claim', tile: 2 });
    expect(claimCost(s, s.ids.indexOf('b'), 1)).toBe(2);
    expect(mapSize(30).w * mapSize(30).h).toBeGreaterThanOrEqual(270);
  });

  it('nitro: race to finish with power-ups', async () => {
    const g = liveGame('nitro', ['a', 'b'], { track: 10 });
    for (let i = 0; i < 20; i++) {
      await g.answer('a');
      const p = g.core.priv('a') as { power: string | null };
      if (p.power) g.core.action('a', { type: 'use' });
    }
    const s = g.core.state as { order: string[] };
    expect(s.order[0]).toBe('a');
  });

  it('solo vault with bots ends only after the goal and every question', async () => {
    let now = 0;
    const core = new GameCore({
      module: getModule('vault'), questions: QS, settings: { durationMs: 0, goalAnswers: 8 }, rng: mulberry32(3),
      clock: () => now, humanId: 'me', keepOrder: true, minAnswerGapMs: 0,
      checker: async (_p, _q, r) => ({ correct: 'choice' in r && r.choice === 1, correct_choices: [1], accepted_answers: [], explanation: null }),
    });
    core.addPlayer(P('me'));
    soloBots('vault').forEach((b) => core.addPlayer(b));
    core.start();
    let answered = 0;
    while (core.phase === 'playing' && answered < 50) {
      now += 1000;
      core.tick();
      const q = core.currentQuestion('me');
      if (q) {
        await core.answer('me', q.id, RIGHT);
        answered += 1;
      } else {
        core.action('me', { type: 'pick', index: 0 });
        const p = core.priv('me') as { stage: string; targets: { id: string }[] };
        if (p.stage === 'target') core.action('me', { type: 'target', id: p.targets[0]!.id });
      }
    }
    expect(core.phase).toBe('ended');
    expect(answered).toBe(8);
    expect(core.scheduler('me')!.allSeen).toBe(true);
    expect(core.players.get('bot-neon')!.stats.answered).toBeGreaterThan(0);
  });

  it('speedrun: misses come back with a penalty', async () => {
    let now = 0;
    const core = new GameCore({
      module: getModule('speedrun'), questions: QS.slice(0, 3), settings: { durationMs: 0 }, clock: () => now, humanId: 'me', keepOrder: true, minAnswerGapMs: 0,
      checker: async (_p, _q, r) => ({ correct: 'choice' in r && r.choice === 1, correct_choices: [1], accepted_answers: [], explanation: null }),
    });
    core.addPlayer(P('me'));
    core.start();
    const first = core.currentQuestion('me')!.id;
    now += 1000;
    await core.answer('me', first, WRONG);
    expect(core.currentQuestion('me')!.id).not.toBe(first);
    for (let i = 0; i < 3; i++) {
      now += 1000;
      const q = core.currentQuestion('me')!;
      await core.answer('me', q.id, RIGHT);
    }
    core.tick();
    expect(core.phase).toBe('ended');
    expect((core.priv('me') as { penaltyMs: number }).penaltyMs).toBe(5000);
  });

  it('classic ends after every question once', async () => {
    let now = 0;
    const core = new GameCore({
      module: getModule('classic'), questions: QS, settings: { durationMs: 0 }, clock: () => now, humanId: 'me', keepOrder: true, minAnswerGapMs: 0,
      checker: async () => ({ correct: true, correct_choices: [1], accepted_answers: [], explanation: null }),
    });
    core.addPlayer(P('me'));
    core.start();
    const seen: string[] = [];
    while (core.currentQuestion('me')) {
      const q = core.currentQuestion('me')!;
      seen.push(q.id);
      now += 500;
      await core.answer('me', q.id, RIGHT);
    }
    core.tick();
    expect(seen).toEqual(QS.map((q) => q.id));
    expect(core.phase).toBe('ended');
  });
});

describe('network flags', () => {
  it('start() marks every player for a private update (synced modes too)', () => {
    const core = new GameCore({ module: getModule('head2head'), questions: QS, keys: KEYS, settings: { durationMs: 60_000 } });
    core.addPlayer(P('a'));
    core.addPlayer(P('b'));
    core.dirtyPriv.clear();
    core.start();
    expect([...core.dirtyPriv].sort()).toEqual(['a', 'b']);
  });
});

describe('live bots (admin testing)', () => {
  const bot = (id: string): PlayerInfo => ({ id, name: id, look, isBot: true, skill: 0.8 });
  for (const mode of ['stock_rush', 'head2head', 'vault', 'nitro', 'tug_of_war', 'tycoon', 'territory']) {
    it(`${mode}: bots answer and act on their own`, () => {
      const g = liveGame(mode, ['host-player']);
      ['b1', 'b2', 'b3'].forEach((b) => g.core.addPlayer(bot(b)));
      for (let i = 0; i < 400 && g.core.phase === 'playing'; i++) g.advance(250);
      const answered = ['b1', 'b2', 'b3'].map((b) => g.core.players.get(b)!.stats.answered);
      expect(Math.max(...answered)).toBeGreaterThan(2);
      // bots never show up in saved results
      expect(g.core.results().every((r) => !r.user_id.startsWith('b'))).toBe(true);
    });
  }
});
