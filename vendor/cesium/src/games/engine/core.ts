import type { ToastTone } from '@/components/toast';
import { QuestionScheduler } from './scheduler';
import { checkAnswer } from './answers';
import {
  EMPTY_STATS,
  type AnswerResponse,
  type CheckResult,
  type CorePlayer,
  type Feedback,
  type FeedItem,
  type GameSettings,
  type ModeCtx,
  type ModeModule,
  type Notice,
  type PlayerInfo,
  type PublicQuestion,
  type QuestionKeyData,
  type Standing,
} from './types';

export type Checker = (pid: string, qid: string, response: AnswerResponse) => Promise<CheckResult>;

export interface CoreOptions {
  module: ModeModule;
  questions: PublicQuestion[];
  /** Live Play: the host has keys and checks locally. */
  keys?: Map<string, QuestionKeyData>;
  /** Solo Play: answers are checked by the server. */
  checker?: Checker;
  settings: GameSettings;
  rng?: () => number;
  clock?: () => number;
  /** keep question order (solo attempts use the server's shuffled order) */
  keepOrder?: boolean;
  humanId?: string | null;
  /** Minimum gap between a player's answers (anti-spam). */
  minAnswerGapMs?: number;
}

interface PlayerQ {
  scheduler: QuestionScheduler;
  current: string | null;
  askedAt: number;
  busy: boolean;
  lastAnswerAt: number;
}

export interface AnswerOutcome {
  ok: boolean;
  error?: string;
  feedback?: Feedback;
}

export interface FinalResult {
  user_id: string;
  rank: number;
  score: number;
  correct: number;
  answered: number;
  team?: string;
}

/**
 * Runs one game: players, question flow, answer checking, timers and the mode module.
 * Has no network code — LiveHost and LocalGame wrap it.
 */
export class GameCore {
  readonly module: ModeModule;
  readonly settings: GameSettings;
  readonly questions: Map<string, PublicQuestion>;
  readonly questionIds: string[];
  readonly players = new Map<string, CorePlayer>();
  phase: 'lobby' | 'playing' | 'ended' = 'lobby';
  startedAt: number | null = null;
  endsAt: number | null = null;
  state: unknown = null;
  feed: FeedItem[] = [];

  private keys?: Map<string, QuestionKeyData>;
  private checker?: Checker;
  private rng: () => number;
  private clock: () => number;
  private keepOrder: boolean;
  private humanId: string | null;
  private minGap: number;
  private pq = new Map<string, PlayerQ>();
  private notices = new Map<string, Notice[]>();
  private feedId = 1;

  /** change tracking for network layers */
  dirtyPub = true;
  dirtyRoster = true;
  readonly dirtyPriv = new Set<string>();
  readonly dirtyQuestion = new Set<string>();

  constructor(opts: CoreOptions) {
    this.module = opts.module;
    this.settings = opts.settings;
    this.questions = new Map(opts.questions.map((q) => [q.id, q]));
    this.questionIds = opts.questions.map((q) => q.id);
    this.keys = opts.keys;
    this.checker = opts.checker;
    this.rng = opts.rng ?? Math.random;
    this.clock = opts.clock ?? Date.now;
    this.keepOrder = !!opts.keepOrder;
    this.humanId = opts.humanId ?? null;
    this.minGap = opts.minAnswerGapMs ?? 250;
    if (this.questionIds.length === 0) throw new Error('This game has no questions.');
  }

  // -------------------------------------------------------------------------
  // Context passed to modules
  // -------------------------------------------------------------------------
  ctx(): ModeCtx {
    return {
      now: this.clock(),
      rng: this.rng,
      players: this.players,
      settings: this.settings,
      questionIds: this.questionIds,
      question: (qid) => this.questions.get(qid),
      notify: (pid, text, tone: ToastTone = 'info') => {
        const list = this.notices.get(pid) ?? [];
        list.push({ text, tone });
        this.notices.set(pid, list.slice(-5));
        this.dirtyPriv.add(pid);
      },
      feed: (text) => {
        this.feed = [...this.feed.slice(-9), { id: this.feedId++, text, at: this.clock() }];
        this.dirtyPub = true;
      },
      touch: (pid) => this.dirtyPriv.add(pid),
      release: (pid) => this.assignQuestion(pid),
      humanId: this.humanId,
      key: (qid) => this.keys?.get(qid),
      allSeen: (pid) => this.pq.get(pid)?.scheduler.allSeen ?? true,
    };
  }

  // -------------------------------------------------------------------------
  // Players
  // -------------------------------------------------------------------------
  addPlayer(info: PlayerInfo): CorePlayer {
    const existing = this.players.get(info.id);
    const now = this.clock();
    if (existing) {
      existing.connected = true;
      existing.lastSeen = now;
      existing.name = info.name;
      existing.look = info.look;
      this.dirtyRoster = true;
      return existing;
    }
    const p: CorePlayer = { ...info, joinedAt: now, connected: true, lastSeen: now, stats: { ...EMPTY_STATS } };
    this.players.set(info.id, p);
    this.pq.set(info.id, {
      scheduler: new QuestionScheduler(this.questionIds, this.rng, this.keepOrder),
      current: null,
      askedAt: 0,
      busy: false,
      lastAnswerAt: 0,
    });
    this.dirtyRoster = true;
    if (this.state !== null) {
      this.module.addPlayer(this.state, info.id, this.ctx());
      if (this.phase === 'playing') this.assignQuestion(info.id);
    }
    this.dirtyPub = true;
    return p;
  }

  setConnected(pid: string, connected: boolean) {
    const p = this.players.get(pid);
    if (!p || p.connected === connected) return;
    p.connected = connected;
    if (connected) p.lastSeen = this.clock();
    this.dirtyRoster = true;
  }

  seen(pid: string) {
    const p = this.players.get(pid);
    if (p) {
      p.lastSeen = this.clock();
      if (!p.connected) this.setConnected(pid, true);
    }
  }

  humans(): CorePlayer[] {
    return [...this.players.values()].filter((p) => !p.isBot);
  }

  /** Mark answers that were already made in a resumed solo attempt. */
  preSeen(pid: string, qids: string[]) {
    this.pq.get(pid)?.scheduler.markSeen(qids);
  }

  scheduler(pid: string): QuestionScheduler | undefined {
    return this.pq.get(pid)?.scheduler;
  }

  // -------------------------------------------------------------------------
  // Lifecycle
  // -------------------------------------------------------------------------
  start() {
    if (this.phase !== 'lobby') return;
    const now = this.clock();
    this.phase = 'playing';
    this.startedAt = now;
    this.endsAt = this.settings.durationMs > 0 ? now + this.settings.durationMs : null;
    this.state = this.module.init(this.ctx());
    for (const pid of this.players.keys()) this.module.addPlayer(this.state, pid, this.ctx());
    for (const pid of this.players.keys()) {
      this.assignQuestion(pid);
      // everyone needs their first private view
      this.dirtyPriv.add(pid);
      this.dirtyQuestion.add(pid);
    }
    this.dirtyPub = true;
    this.dirtyRoster = true;
  }

  end() {
    if (this.phase === 'ended') return;
    this.phase = 'ended';
    for (const q of this.pq.values()) q.current = null;
    this.dirtyPub = true;
    for (const pid of this.players.keys()) {
      this.dirtyPriv.add(pid);
      this.dirtyQuestion.add(pid);
    }
  }

  /** Solo games only end once the student has answered every question at least once. */
  private isOver(ctx: ModeCtx): boolean {
    if (this.state === null || !this.module.isOver?.(this.state, ctx)) return false;
    if (this.humanId) return ctx.allSeen(this.humanId);
    return true;
  }

  /** Extend or shorten the timer (host control). */
  addTime(ms: number) {
    if (this.endsAt === null) return;
    this.endsAt = Math.max(this.clock() + 5000, this.endsAt + ms);
    this.dirtyPub = true;
  }

  tick(): boolean {
    if (this.phase !== 'playing' || this.state === null) return false;
    const ctx = this.ctx();
    if (this.module.tick?.(this.state, ctx)) this.dirtyPub = true;
    // Bots
    for (const p of this.players.values()) {
      if (!p.isBot || !p.connected) continue;
      this.botStep(p);
    }
    // Players who were waiting may be released by ticks (respawns, timers)
    if (this.module.flow === 'personal') {
      for (const [pid, q] of this.pq) {
        if (!q.current && !q.busy && (this.module.canAnswer?.(this.state, pid, ctx) ?? true)) this.assignQuestion(pid);
      }
    }
    if ((this.endsAt !== null && ctx.now >= this.endsAt) || this.isOver(ctx)) {
      this.end();
      return true;
    }
    return this.dirtyPub;
  }

  // -------------------------------------------------------------------------
  // Questions & answers
  // -------------------------------------------------------------------------
  private assignQuestion(pid: string) {
    if (this.phase !== 'playing' || this.module.flow !== 'personal' || this.state === null) return;
    const q = this.pq.get(pid);
    if (!q || q.current || q.busy) return;
    const ctx = this.ctx();
    if (!(this.module.canAnswer?.(this.state, pid, ctx) ?? true)) return;
    const custom = this.module.nextQuestion?.(this.state, pid, ctx);
    const next = custom === undefined ? q.scheduler.next(this.rng) : custom;
    if (!next) return;
    q.current = next;
    q.askedAt = this.clock();
    this.dirtyQuestion.add(pid);
  }

  currentQuestion(pid: string): PublicQuestion | null {
    if (this.phase !== 'playing') return null;
    if (this.module.flow === 'synced') {
      const sq = this.state !== null ? this.module.syncedQuestion?.(this.state) : null;
      return sq ? this.questions.get(sq.qid) ?? null : null;
    }
    const cur = this.pq.get(pid)?.current;
    return cur ? this.questions.get(cur) ?? null : null;
  }

  async answer(pid: string, qid: string, response: AnswerResponse): Promise<AnswerOutcome> {
    const player = this.players.get(pid);
    const q = this.pq.get(pid);
    if (!player || !q || this.phase !== 'playing' || this.state === null) return { ok: false, error: 'not_playing' };
    const now = this.clock();
    if (q.busy) return { ok: false, error: 'busy' };
    if (now - q.lastAnswerAt < this.minGap) return { ok: false, error: 'too_fast' };

    let askedAt: number;
    if (this.module.flow === 'synced') {
      const sq = this.module.syncedQuestion?.(this.state);
      if (!sq || sq.qid !== qid) return { ok: false, error: 'stale_question' };
      if (!(this.module.canAnswer?.(this.state, pid, this.ctx()) ?? true)) return { ok: false, error: 'cannot_answer' };
      askedAt = sq.startedAt;
    } else {
      if (q.current !== qid) return { ok: false, error: 'stale_question' };
      askedAt = q.askedAt;
    }
    const question = this.questions.get(qid);
    if (!question) return { ok: false, error: 'unknown_question' };

    q.busy = true;
    q.lastAnswerAt = now;
    let result: CheckResult;
    try {
      if (this.keys) {
        const key = this.keys.get(qid);
        if (!key) throw new Error('missing key');
        result = checkAnswer(question.kind, key, response);
      } else if (this.checker) {
        result = await this.checker(pid, qid, response);
      } else {
        throw new Error('no answer checker');
      }
    } catch (e) {
      q.busy = false;
      return { ok: false, error: e instanceof Error ? e.message : 'check_failed' };
    }
    q.busy = false;
    if (this.phase !== 'playing') return { ok: false, error: 'game_over' };

    return { ok: true, feedback: this.applyAnswer(pid, qid, result.correct, now - askedAt, response, result) };
  }

  /** Applies a checked answer (also used directly for bots). */
  applyAnswer(pid: string, qid: string, correct: boolean, elapsedMs: number, response: AnswerResponse, result?: CheckResult): Feedback {
    const player = this.players.get(pid)!;
    const q = this.pq.get(pid)!;
    const s = player.stats;
    s.answered += 1;
    if (correct) {
      s.correct += 1;
      s.streak += 1;
      s.bestStreak = Math.max(s.bestStreak, s.streak);
    } else {
      s.streak = 0;
    }
    q.scheduler.record(qid, correct);
    const ctx = { ...this.ctx(), qid, elapsedMs: Math.max(0, elapsedMs), streak: s.streak };
    let reward: string | void = undefined;
    if (this.module.flow === 'synced') {
      this.module.onSyncedAnswer?.(this.state, pid, qid, correct, ctx);
    } else {
      q.current = null;
      reward = this.module.onAnswer?.(this.state, pid, correct, ctx);
      this.assignQuestion(pid);
    }
    this.dirtyPub = true;
    this.dirtyPriv.add(pid);
    this.dirtyQuestion.add(pid);
    return {
      qid,
      response,
      correct,
      correct_choices: result?.correct_choices ?? null,
      accepted_answers: result?.accepted_answers ?? null,
      explanation: result?.explanation ?? null,
      streak: s.streak,
      reward: reward || undefined,
    };
  }

  action(pid: string, action: unknown) {
    if (this.phase !== 'playing' || this.state === null || !this.players.has(pid)) return;
    try {
      this.module.onAction?.(this.state, pid, action, this.ctx());
    } catch (e) {
      console.warn('bad action', e);
      return;
    }
    this.dirtyPub = true;
    this.dirtyPriv.add(pid);
    this.assignQuestion(pid);
  }

  // -------------------------------------------------------------------------
  // Bots (solo games)
  // -------------------------------------------------------------------------
  private botNext = new Map<string, number>();
  private botSynced = new Map<string, string>();
  private botStep(p: CorePlayer) {
    if (this.state === null) return;
    const now = this.clock();
    const ctx = this.ctx();
    if (this.module.botAct) {
      this.module.botAct(this.state, p.id, ctx);
      this.dirtyPub = true;
    }
    const q = this.pq.get(p.id)!;
    if (this.module.flow === 'synced') {
      // Synced rounds (Head2Head): answer the shared question once, a few seconds in.
      const sq = this.module.syncedQuestion?.(this.state);
      if (!sq || this.botSynced.get(p.id) === sq.qid) return;
      if (!(this.module.canAnswer?.(this.state, p.id, ctx) ?? true)) return;
      const due = this.botNext.get(p.id);
      if (due === undefined) {
        this.botNext.set(p.id, now + 1500 + this.rng() * 4500);
        return;
      }
      if (now < due) return;
      this.botNext.delete(p.id);
      this.botSynced.set(p.id, sq.qid);
      this.applyAnswer(p.id, sq.qid, this.rng() < (p.skill ?? 0.7), now - sq.startedAt, { choice: 0 });
      return;
    }
    if (!q.current) return;
    const due = this.botNext.get(p.id);
    if (due === undefined) {
      // Pace bots off the human's own answer speed so solo races stay close for fast and slow students.
      const human = this.humanId ? this.players.get(this.humanId) : undefined;
      const humanPace = human && human.stats.answered >= 2 && this.startedAt ? (now - this.startedAt) / human.stats.answered : 4500;
      const delay = Math.max(1200, Math.min(9000, humanPace * (0.8 + this.rng() * 0.5)));
      this.botNext.set(p.id, now + delay);
      return;
    }
    if (now < due) return;
    this.botNext.delete(p.id);
    const skill = p.skill ?? 0.7;
    this.applyAnswer(p.id, q.current, this.rng() < skill, now - q.askedAt, { choice: 0 });
  }

  // -------------------------------------------------------------------------
  // Views
  // -------------------------------------------------------------------------
  pub(): unknown {
    return this.state === null ? null : this.module.pub(this.state, this.ctx());
  }

  priv(pid: string): unknown {
    return this.state === null ? null : this.module.priv(this.state, pid, this.ctx());
  }

  drainNotices(pid: string): Notice[] {
    const n = this.notices.get(pid) ?? [];
    this.notices.delete(pid);
    return n;
  }

  standings(): Standing[] {
    if (this.state === null) return [];
    return this.module.standings(this.state, this.ctx());
  }

  results(): FinalResult[] {
    const st = this.standings();
    const ranked = st.filter((s) => !this.players.get(s.id)?.isBot);
    const out: FinalResult[] = [];
    let rank = 0;
    let prevScore: number | null = null;
    let position = 0;
    for (const s of st) {
      position += 1;
      if (prevScore === null || s.score !== prevScore) rank = position;
      prevScore = s.score;
      const p = this.players.get(s.id);
      if (!p || p.isBot) continue;
      out.push({ user_id: s.id, rank, score: Math.round(s.score), correct: p.stats.correct, answered: p.stats.answered, team: s.team });
    }
    // players who never made it into standings (joined but nothing recorded)
    for (const p of this.humans()) {
      if (!out.some((r) => r.user_id === p.id)) {
        out.push({ user_id: p.id, rank: ranked.length + 1, score: 0, correct: p.stats.correct, answered: p.stats.answered });
      }
    }
    return out;
  }

  roster(): Record<string, PlayerInfo> {
    const r: Record<string, PlayerInfo> = {};
    for (const p of this.players.values()) r[p.id] = { id: p.id, name: p.name, look: p.look, isBot: p.isBot };
    return r;
  }

  // -------------------------------------------------------------------------
  // Persistence (host refresh recovery)
  // -------------------------------------------------------------------------
  snapshot(): string {
    return JSON.stringify({
      v: 1,
      phase: this.phase,
      startedAt: this.startedAt,
      endsAt: this.endsAt,
      state: this.state,
      feed: this.feed,
      feedId: this.feedId,
      players: [...this.players.values()],
      pq: [...this.pq.entries()].map(([id, q]) => [id, { s: q.scheduler.toJSON(), current: q.current, askedAt: q.askedAt }]),
    });
  }

  restore(raw: string): boolean {
    try {
      const j = JSON.parse(raw);
      if (j.v !== 1) return false;
      this.phase = j.phase;
      this.startedAt = j.startedAt;
      this.endsAt = j.endsAt;
      this.state = j.state;
      this.feed = j.feed ?? [];
      this.feedId = j.feedId ?? 1;
      this.players.clear();
      for (const p of j.players as CorePlayer[]) this.players.set(p.id, { ...p, connected: false });
      this.pq.clear();
      for (const [id, q] of j.pq as [string, { s: ReturnType<QuestionScheduler['toJSON']>; current: string | null; askedAt: number }][]) {
        this.pq.set(id, { scheduler: QuestionScheduler.fromJSON(q.s), current: q.current, askedAt: q.askedAt, busy: false, lastAnswerAt: 0 });
      }
      this.dirtyPub = true;
      this.dirtyRoster = true;
      for (const id of this.players.keys()) {
        this.dirtyPriv.add(id);
        this.dirtyQuestion.add(id);
      }
      return true;
    } catch {
      return false;
    }
  }
}
