import { every } from '@/lib/ticker';
import { GameCore, type FinalResult } from './core';
import { LiveChannel, allTopic, playerTopic } from './transport';
import { isValidResponse } from './answers';
import type { FeedItem, GameSettings, ModeModule, PlayerInfo, PublicQuestion, QuestionKeyData, Standing } from './types';
import { loadLocal, removeLocal, saveLocal } from '@/lib/prefs';

export interface HostView {
  phase: 'lobby' | 'playing' | 'ended';
  pub: unknown;
  standings: Standing[];
  roster: Record<string, PlayerInfo & { connected: boolean; joined: boolean }>;
  feed: FeedItem[];
  startedAt: number | null;
  endsAt: number | null;
  joinedCount: number;
  results: FinalResult[] | null;
  saveState: 'idle' | 'saving' | 'saved' | 'error';
  saveError: string | null;
  channelOk: boolean;
  version: number;
}

export interface HostOptions {
  sessionId: string;
  module: ModeModule;
  questions: PublicQuestion[];
  keys: Map<string, QuestionKeyData>;
  settings: GameSettings;
  /** Everyone in the class — they're auto-added (no join codes). */
  classRoster: PlayerInfo[];
  /** persist results; throws on failure */
  onFinish: (results: FinalResult[]) => Promise<void>;
  onStatus: (status: 'running') => Promise<void>;
}

const TICK_MS = 250;
const KEEPALIVE_MS = 3000;
const OFFLINE_AFTER_MS = 45_000;

/**
 * The teacher's browser runs the game. It owns the GameCore and talks to each student
 * on their private channel; the class-wide channel carries the shared scoreboard/state.
 * Messages are batched and throttled to stay inside Supabase's free-tier realtime limits.
 */
export class LiveHost {
  readonly core: GameCore;
  private opts: HostOptions;
  private all: LiveChannel | null = null;
  private chans = new Map<string, LiveChannel>();
  private rosterById = new Map<string, PlayerInfo>();
  private botCount = 0;
  private timer: (() => void) | null = null;
  private lastPub = 0;
  private lastRoster = 0;
  private lastPrivAt = new Map<string, number>();
  private lastUrgentKey = '';
  private lastSave = 0;
  private listeners = new Set<() => void>();
  private view: HostView;
  private disposed = false;
  private finishing = false;

  constructor(opts: HostOptions) {
    this.opts = opts;
    this.core = new GameCore({ module: opts.module, questions: opts.questions, keys: opts.keys, settings: opts.settings });
    for (const p of opts.classRoster) this.rosterById.set(p.id, p);
    this.view = this.buildView(0);
  }

  /**
   * The game is already running in the database (teacher refreshed or switched devices).
   * Restore this browser's snapshot if there is one; otherwise start fresh.
   */
  resumeRunning(): 'restored' | 'restarted' {
    const snap = loadLocal<string | null>(this.snapKey, null);
    if (snap && this.core.restore(snap) && this.core.phase === 'playing') {
      for (const p of this.core.players.values()) {
        const info = this.rosterById.get(p.id);
        if (info) Object.assign(p, { name: info.name, look: info.look });
      }
      this.emit();
      return 'restored';
    }
    this.core.start();
    this.emit();
    return 'restarted';
  }

  private get snapKey() {
    return `cesium:host:${this.opts.sessionId}`;
  }

  // ---------------------------------------------------------------------------
  // Lifecycle
  // ---------------------------------------------------------------------------
  /** Safe to call again after dispose() (React StrictMode remounts). */
  connect() {
    this.disposed = false;
    this.all = new LiveChannel(allTopic(this.opts.sessionId), (e, p) => this.onAll(e, p));
    this.all.onStatus = () => this.emit();
    this.all.join();
    // Join every student's private channel, staggered to respect channel-join rate limits.
    this.opts.classRoster.forEach((p, i) => {
      const ch = new LiveChannel(playerTopic(this.opts.sessionId, p.id), (e, payload) => this.onPlayer(p.id, e, payload));
      this.chans.set(p.id, ch);
      ch.join(200 + i * 70);
    });
    this.timer?.();
    this.timer = every(TICK_MS, () => this.loop());
  }

  dispose() {
    this.disposed = true;
    this.timer?.();
    this.timer = null;
    this.all?.close();
    this.all = null;
    for (const c of this.chans.values()) c.close();
    this.chans.clear();
  }

  async start() {
    if (this.core.phase !== 'lobby') return;
    await this.opts.onStatus('running');
    this.core.start();
    this.lastUrgentKey = '';
    this.flush(true);
    this.emit();
  }

  /** End the game, broadcast the podium and save results. Safe to call again to retry a failed save. */
  async finish() {
    if (this.finishing) return;
    this.finishing = true;
    if (this.core.phase !== 'ended') this.core.end();
    const results = this.core.results();
    const standings = this.core.standings();
    this.all?.send('end', { standings, results: results.map((r) => ({ id: r.user_id, rank: r.rank })) });
    for (const [pid, ch] of this.chans) ch.send('end', { standings, mine: results.find((r) => r.user_id === pid) ?? null });
    this.view = { ...this.buildView(this.view.version + 1), results, saveState: 'saving', saveError: null };
    this.notify();
    try {
      await this.opts.onFinish(results);
      this.view = { ...this.view, saveState: 'saved', version: this.view.version + 1 };
      removeLocal(this.snapKey);
      this.all?.send('saved', {});
    } catch (e) {
      this.view = { ...this.view, saveState: 'error', saveError: e instanceof Error ? e.message : 'Could not save results', version: this.view.version + 1 };
    } finally {
      this.finishing = false;
      this.notify();
    }
  }

  addTime(ms: number) {
    this.core.addTime(ms);
    this.flush(true);
    this.emit();
  }

  /** Admin testing: add computer players so every live mode can be tried without a class full of students. */
  addBots(count: number) {
    const names = ['Neon', 'Argon', 'Xenon', 'Radon', 'Krypton', 'Helium', 'Boron', 'Cobalt', 'Nickel', 'Zinc', 'Iodine', 'Sodium', 'Carbon', 'Silicon', 'Copper', 'Iron'];
    const colors = ['#22c55e', '#f59e0b', '#3b7dd8', '#e0457b', '#f0502f', '#14b8a6', '#f97316', '#64748b'];
    for (let i = 0; i < count; i++) {
      const n = this.botCount++;
      const id = `bot-${n}-${Math.random().toString(36).slice(2, 7)}`;
      const info: PlayerInfo = {
        id,
        name: `${names[n % names.length]}${n >= names.length ? ` ${Math.floor(n / names.length) + 1}` : ''} (bot)`,
        look: { color: colors[n % colors.length]!, head: null, face: null, body: null, background: null },
        isBot: true,
        skill: 0.55 + Math.random() * 0.35,
      };
      this.rosterById.set(id, info);
      this.core.addPlayer(info);
    }
    this.flush(true);
    this.emit();
  }

  /** Remove a disruptive player from this game (they stay in the class). */
  kick(pid: string) {
    const ch = this.chans.get(pid);
    ch?.send('kicked', {});
    this.core.setConnected(pid, false);
    this.rosterById.delete(pid);
    ch?.close();
    this.chans.delete(pid);
    this.emit();
  }

  // ---------------------------------------------------------------------------
  // Inbound
  // ---------------------------------------------------------------------------
  private onAll(_event: string, _payload: Record<string, unknown>) {
    // Players can't send on the class channel (RLS); nothing to do.
  }

  private onPlayer(pid: string, event: string, payload: Record<string, unknown>) {
    if (this.disposed) return;
    const info = this.rosterById.get(pid);
    if (!info) return;
    switch (event) {
      case 'hello': {
        // Auto-add: anyone in the class who opens the game is in. No codes.
        const fresh = !this.core.players.has(pid);
        this.core.addPlayer(info);
        this.core.seen(pid);
        this.welcome(pid);
        if (fresh) this.emit();
        break;
      }
      case 'ping':
        this.core.seen(pid);
        break;
      case 'bye':
        this.core.setConnected(pid, false);
        this.emit();
        break;
      case 'answer': {
        this.core.seen(pid);
        const qid = typeof payload.qid === 'string' ? payload.qid : '';
        const r = payload.r;
        if (!isValidResponse(r)) return;
        void this.core.answer(pid, qid, r).then((out) => {
          const ch = this.chans.get(pid);
          if (!ch) return;
          if (!out.ok) {
            ch.send('res', { error: out.error ?? 'rejected', question: this.core.currentQuestion(pid) });
            return;
          }
          ch.send('res', {
            feedback: out.feedback,
            question: this.core.currentQuestion(pid),
            priv: this.core.priv(pid),
            stats: this.core.players.get(pid)?.stats,
            notices: this.core.drainNotices(pid),
          });
          this.core.dirtyPriv.delete(pid);
          this.core.dirtyQuestion.delete(pid);
          this.lastPrivAt.set(pid, Date.now());
          this.emit();
        });
        break;
      }
      case 'act': {
        this.core.seen(pid);
        this.core.action(pid, payload.a);
        // Respond right away so choices feel instant
        this.sendPrivate(pid, true);
        this.emit();
        break;
      }
    }
  }

  private welcome(pid: string) {
    const ch = this.chans.get(pid);
    if (!ch) return;
    ch.send('welcome', {
      phase: this.core.phase,
      mode: this.opts.module.id,
      roster: this.core.roster(),
      pub: this.core.pub(),
      sq: this.syncedQuestion(),
      priv: this.core.priv(pid),
      question: this.core.currentQuestion(pid),
      stats: this.core.players.get(pid)?.stats,
      endsAt: this.core.endsAt,
      startedAt: this.core.startedAt,
      feed: this.core.feed,
      standings: this.core.phase === 'ended' ? this.core.standings() : null,
    });
    this.core.dirtyPriv.delete(pid);
    this.core.dirtyQuestion.delete(pid);
  }

  // ---------------------------------------------------------------------------
  // Outbound (throttled)
  // ---------------------------------------------------------------------------
  private syncedQuestion(): PublicQuestion | null {
    if (this.opts.module.flow !== 'synced' || this.core.state === null || this.core.phase !== 'playing') return null;
    const sq = this.opts.module.syncedQuestion?.(this.core.state);
    return sq ? this.core.questions.get(sq.qid) ?? null : null;
  }

  private pubInterval(): number {
    const n = Math.max(1, this.core.humans().filter((p) => p.connected).length);
    return Math.max(500, Math.min(1500, n * 35));
  }

  private loop() {
    if (this.disposed) return;
    const now = Date.now();
    if (this.core.phase === 'playing') {
      this.core.tick();
      if ((this.core.phase as string) === 'ended') {
        void this.finish();
        return;
      }
    }
    for (const p of this.core.players.values()) {
      if (!p.isBot && p.connected && now - p.lastSeen > OFFLINE_AFTER_MS) this.core.setConnected(p.id, false);
    }
    this.flush(false);
    if (this.core.phase === 'playing' && now - this.lastSave > 3000) {
      this.lastSave = now;
      saveLocal(this.snapKey, this.core.snapshot());
    }
  }

  private flush(force: boolean) {
    const now = Date.now();
    if (this.core.dirtyRoster && (force || now - this.lastRoster > 1000)) {
      this.core.dirtyRoster = false;
      this.lastRoster = now;
      this.all?.send('roster', { roster: this.core.roster() });
      this.emit();
    }
    const pub = this.core.phase === 'playing' ? this.core.pub() : null;
    const sq = this.syncedQuestion();
    const urgentKey = `${this.core.phase}|${sq?.id ?? ''}|${(pub as { phase?: string } | null)?.phase ?? ''}|${this.core.endsAt ?? ''}`;
    const urgent = urgentKey !== this.lastUrgentKey;
    const due = this.core.dirtyPub && now - this.lastPub >= this.pubInterval();
    if (force || urgent || due || now - this.lastPub > KEEPALIVE_MS) {
      this.lastUrgentKey = urgentKey;
      this.lastPub = now;
      this.core.dirtyPub = false;
      this.all?.send('pub', {
        phase: this.core.phase,
        pub,
        sq,
        endsAt: this.core.endsAt,
        startedAt: this.core.startedAt,
        feed: this.core.feed.slice(-6),
        n: this.core.humans().length,
      });
      this.emit();
    }
    for (const pid of [...this.core.dirtyPriv, ...this.core.dirtyQuestion]) this.sendPrivate(pid, force);
  }

  private sendPrivate(pid: string, force: boolean) {
    if (!this.core.dirtyPriv.has(pid) && !this.core.dirtyQuestion.has(pid) && !force) return;
    const now = Date.now();
    if (!force && now - (this.lastPrivAt.get(pid) ?? 0) < 250) return;
    const ch = this.chans.get(pid);
    if (!ch || !this.core.players.has(pid)) {
      this.core.dirtyPriv.delete(pid);
      this.core.dirtyQuestion.delete(pid);
      return;
    }
    this.lastPrivAt.set(pid, now);
    ch.send('priv', {
      priv: this.core.priv(pid),
      question: this.core.currentQuestion(pid),
      stats: this.core.players.get(pid)?.stats,
      notices: this.core.drainNotices(pid),
    });
    this.core.dirtyPriv.delete(pid);
    this.core.dirtyQuestion.delete(pid);
  }

  // ---------------------------------------------------------------------------
  // React binding
  // ---------------------------------------------------------------------------
  subscribe = (l: () => void) => {
    this.listeners.add(l);
    return () => this.listeners.delete(l);
  };

  getView = (): HostView => this.view;

  private emitQueued = false;
  private emit() {
    if (this.emitQueued) return;
    this.emitQueued = true;
    queueMicrotask(() => {
      this.emitQueued = false;
      this.view = { ...this.buildView(this.view.version + 1), results: this.view.results, saveState: this.view.saveState, saveError: this.view.saveError };
      this.notify();
    });
  }

  private notify() {
    this.listeners.forEach((l) => l());
  }

  private buildView(version: number): HostView {
    const roster: HostView['roster'] = {};
    for (const p of this.rosterById.values()) {
      const cp = this.core?.players.get(p.id);
      roster[p.id] = { ...p, connected: !!cp?.connected, joined: !!cp };
    }
    return {
      phase: this.core?.phase ?? 'lobby',
      pub: this.core && this.core.phase !== 'lobby' ? this.core.pub() : null,
      standings: this.core && this.core.phase !== 'lobby' ? this.core.standings() : [],
      roster,
      feed: this.core?.feed ?? [],
      startedAt: this.core?.startedAt ?? null,
      endsAt: this.core?.endsAt ?? null,
      joinedCount: this.core ? this.core.humans().filter((p) => p.connected).length : 0,
      results: null,
      saveState: 'idle',
      saveError: null,
      channelOk: this.all?.joined ?? false,
      version,
    };
  }
}
