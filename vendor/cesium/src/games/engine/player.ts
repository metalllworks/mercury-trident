import { every } from '@/lib/ticker';
import { ClockSync, LiveChannel, allTopic, playerTopic } from './transport';
import { EMPTY_STATS, type AnswerResponse, type Feedback, type Notice, type PlayerStats, type PlayerView, type PublicQuestion, type Standing } from './types';
import { toast } from '@/components/toast';
import { play } from '@/lib/sound';

export interface GameClient {
  subscribe(l: () => void): () => void;
  getView(): PlayerView;
  answer(qid: string, response: AnswerResponse): void;
  act(action: unknown): void;
  /** host-clock now (for timers) */
  now(): number;
  toLocal(ts: number): number;
}

interface EndInfo {
  mine?: { rank: number } | null;
}

/** A student's connection to a live game hosted in the teacher's browser. */
export class LivePlayerClient implements GameClient {
  private all: LiveChannel | null = null;
  private mine: LiveChannel | null = null;
  private sessionId: string;
  private view: PlayerView;
  private listeners = new Set<() => void>();
  private clock = new ClockSync();
  private helloTimer: (() => void) | null = null;
  private pingTimer: (() => void) | null = null;
  private watchdog: (() => void) | null = null;
  private lastHostMsg = 0;
  private welcomed = false;
  private answerTimeout: number | null = null;
  private disposed = false;
  kicked = false;
  endInfo: EndInfo = {};

  constructor(sessionId: string, me: string, mode: string) {
    this.view = {
      phase: 'connecting', mode, me, pub: null, priv: null, question: null, feedback: null, endsAt: null, startedAt: null,
      roster: {}, feed: [], standings: null, stats: { ...EMPTY_STATS }, hostOnline: false, checking: false,
    };
    this.sessionId = sessionId;
  }

  /** Safe to call again after dispose() (React StrictMode remounts). */
  connect() {
    this.disposed = false;
    this.welcomed = false;
    this.all = new LiveChannel(allTopic(this.sessionId), (e, p) => this.onMessage(e, p));
    this.mine = new LiveChannel(playerTopic(this.sessionId, this.view.me), (e, p) => this.onMessage(e, p));
    this.mine.onStatus = (st) => {
      if (st === 'joined') this.sendHello();
    };
    // Spread out joins when a whole class opens the game at once.
    const jitter = Math.floor(Math.random() * 1200);
    this.all.join(jitter);
    this.mine.join(jitter + 150);
    this.helloTimer = every(3000, () => {
      if (!this.welcomed) this.sendHello();
    });
    this.pingTimer = every(10_000, () => this.mine?.send('ping', {}));
    this.watchdog = every(2000, () => {
      const online = Date.now() - this.lastHostMsg < 12_000;
      if (online !== this.view.hostOnline) this.patch({ hostOnline: online });
    });
    window.addEventListener('pagehide', this.onLeave);
  }

  private onLeave = () => this.mine?.send('bye', {});

  dispose() {
    this.disposed = true;
    this.onLeave();
    window.removeEventListener('pagehide', this.onLeave);
    for (const t of [this.helloTimer, this.pingTimer, this.watchdog]) t?.();
    this.helloTimer = this.pingTimer = this.watchdog = null;
    if (this.answerTimeout !== null) window.clearTimeout(this.answerTimeout);
    const all = this.all;
    const mine = this.mine;
    this.all = this.mine = null;
    // let the "bye" go out first
    window.setTimeout(() => {
      all?.close();
      mine?.close();
    }, 50);
  }

  private sendHello() {
    this.mine?.send('hello', {});
  }

  private onMessage(event: string, p: Record<string, unknown>) {
    if (this.disposed) return;
    this.lastHostMsg = Date.now();
    this.clock.add(p.t);
    if (!this.view.hostOnline) this.view = { ...this.view, hostOnline: true };

    switch (event) {
      case 'welcome':
        this.welcomed = true;
        this.patch({
          phase: p.phase as PlayerView['phase'],
          roster: (p.roster as PlayerView['roster']) ?? {},
          pub: p.pub ?? null,
          priv: p.priv ?? null,
          question: (p.sq as PublicQuestion | null) ?? (p.question as PublicQuestion | null) ?? null,
          stats: (p.stats as PlayerStats) ?? this.view.stats,
          endsAt: (p.endsAt as number | null) ?? null,
          startedAt: (p.startedAt as number | null) ?? null,
          feed: (p.feed as PlayerView['feed']) ?? [],
          standings: (p.standings as Standing[] | null) ?? null,
        });
        break;
      case 'roster':
        this.patch({ roster: (p.roster as PlayerView['roster']) ?? {} });
        break;
      case 'pub': {
        const phase = p.phase as PlayerView['phase'];
        const update: Partial<PlayerView> = {
          phase: this.view.phase === 'ended' ? 'ended' : phase,
          pub: p.pub ?? null,
          endsAt: (p.endsAt as number | null) ?? null,
          startedAt: (p.startedAt as number | null) ?? null,
          feed: (p.feed as PlayerView['feed']) ?? this.view.feed,
        };
        // synced games (Head2Head) carry the shared question in the broadcast
        if ('sq' in p && this.view.mode === 'head2head') {
          const sq = (p.sq as PublicQuestion | null) ?? null;
          if (sq?.id !== this.view.question?.id) update.feedback = null;
          update.question = sq;
        }
        if (phase === 'playing' && this.view.phase === 'lobby') play('alert');
        this.patch(update);
        if (phase === 'playing' && !this.welcomed) this.sendHello();
        break;
      }
      case 'priv':
        this.applyPrivate(p);
        break;
      case 'res': {
        if (this.answerTimeout !== null) window.clearTimeout(this.answerTimeout);
        if (p.error) {
          this.patch({ checking: false, question: this.view.mode === 'head2head' ? this.view.question : ((p.question as PublicQuestion | null) ?? this.view.question) });
          break;
        }
        const fb = p.feedback as Feedback;
        play(fb.correct ? 'correct' : 'wrong');
        this.applyPrivate(p, { feedback: fb, checking: false });
        break;
      }
      case 'end': {
        this.endInfo = { mine: (p.mine as EndInfo['mine']) ?? null };
        this.patch({ phase: 'ended', standings: (p.standings as Standing[]) ?? [], question: null });
        play('win');
        break;
      }
      case 'kicked':
        this.kicked = true;
        this.patch({ phase: 'ended', question: null });
        toast('Your teacher removed you from this game.', 'error');
        break;
    }
  }

  private applyPrivate(p: Record<string, unknown>, extra: Partial<PlayerView> = {}) {
    const notices = (p.notices as Notice[] | undefined) ?? [];
    for (const n of notices) {
      toast(n.text, n.tone);
      if (n.tone === 'error') play('hit');
    }
    const update: Partial<PlayerView> = { ...extra };
    if ('priv' in p) update.priv = p.priv;
    if ('stats' in p && p.stats) update.stats = p.stats as PlayerStats;
    if (this.view.mode !== 'head2head' && 'question' in p) update.question = (p.question as PublicQuestion | null) ?? null;
    this.patch(update);
  }

  answer(qid: string, response: AnswerResponse) {
    if (this.view.checking) return;
    this.patch({ checking: true });
    this.mine?.send('answer', { qid, r: response });
    if (this.answerTimeout !== null) window.clearTimeout(this.answerTimeout);
    this.answerTimeout = window.setTimeout(() => {
      if (this.view.checking) {
        this.patch({ checking: false });
        toast('That answer didn’t go through. Try it again.', 'error');
        this.sendHello();
      }
    }, 8000);
  }

  act(action: unknown) {
    play('click');
    this.mine?.send('act', { a: action });
  }

  now() {
    return this.clock.now();
  }

  toLocal(ts: number) {
    return this.clock.toLocal(ts);
  }

  subscribe = (l: () => void) => {
    this.listeners.add(l);
    return () => this.listeners.delete(l);
  };

  getView = () => this.view;

  private patch(u: Partial<PlayerView>) {
    this.view = { ...this.view, ...u };
    this.listeners.forEach((l) => l());
  }
}
