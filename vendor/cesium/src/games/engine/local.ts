import { GameCore, type Checker } from './core';
import type { GameClient } from './player';
import { EMPTY_STATS, type AnswerResponse, type GameSettings, type ModeModule, type PlayerInfo, type PlayerView, type PublicQuestion } from './types';
import { toast } from '@/components/toast';
import { play } from '@/lib/sound';
import { loadLocal, removeLocal, saveLocal } from '@/lib/prefs';

export interface LocalGameOptions {
  module: ModeModule;
  me: PlayerInfo;
  bots: PlayerInfo[];
  questions: PublicQuestion[];
  settings: GameSettings;
  checker: Checker;
  /** questions already answered in this attempt (resume) */
  alreadyAnswered: string[];
  /** called once when the game ends */
  onEnd: (core: GameCore) => void;
  /** localStorage key to resume after a refresh */
  saveKey: string;
}

/** Solo Play: the whole game runs in the student's browser; every answer is checked by the server. */
export class LocalGame implements GameClient {
  readonly core: GameCore;
  private opts: LocalGameOptions;
  private view: PlayerView;
  private listeners = new Set<() => void>();
  private timer: number | null = null;
  private ended = false;
  private lastSave = 0;

  constructor(opts: LocalGameOptions) {
    this.opts = opts;
    this.core = new GameCore({
      module: opts.module, questions: opts.questions, checker: opts.checker, settings: opts.settings,
      keepOrder: true, humanId: opts.me.id, minAnswerGapMs: 350,
    });
    const snap = loadLocal<string | null>(opts.saveKey, null);
    const restored = !!snap && this.core.restore(snap) && this.core.phase === 'playing';
    if (!restored) {
      this.core.addPlayer(opts.me);
      for (const b of opts.bots) this.core.addPlayer(b);
      this.core.preSeen(opts.me.id, opts.alreadyAnswered);
      this.core.start();
    } else {
      for (const p of this.core.players.values()) p.connected = true;
      this.core.preSeen(opts.me.id, opts.alreadyAnswered);
    }
    this.view = this.build(null);
  }

  connect() {
    if (this.timer !== null) window.clearInterval(this.timer);
    this.timer = window.setInterval(() => this.loop(), 250);
  }

  dispose() {
    if (this.timer !== null) window.clearInterval(this.timer);
    this.timer = null;
  }

  private loop() {
    if (this.ended) return;
    const changed = this.core.tick();
    if (this.core.phase === 'ended') {
      this.finish();
      return;
    }
    if (changed || this.core.dirtyPriv.size || this.core.dirtyQuestion.size) this.refresh();
    if (Date.now() - this.lastSave > 2000) {
      this.lastSave = Date.now();
      saveLocal(this.opts.saveKey, this.core.snapshot());
    }
  }

  private finish() {
    if (this.ended) return;
    this.ended = true;
    removeLocal(this.opts.saveKey);
    this.view = { ...this.build(this.view.feedback), phase: 'ended', standings: this.core.standings(), question: null };
    this.notify();
    play('win');
    this.opts.onEnd(this.core);
  }

  private refresh(extra: Partial<PlayerView> = {}) {
    const me = this.opts.me.id;
    for (const n of this.core.drainNotices(me)) toast(n.text, n.tone);
    this.core.dirtyPriv.clear();
    this.core.dirtyQuestion.clear();
    this.core.dirtyPub = false;
    this.view = { ...this.build(this.view.feedback), ...extra };
    this.notify();
  }

  private build(feedback: PlayerView['feedback']): PlayerView {
    const me = this.opts.me.id;
    return {
      phase: this.core.phase === 'ended' ? 'ended' : 'playing',
      mode: this.opts.module.id,
      me,
      pub: this.core.pub(),
      priv: this.core.priv(me),
      question: this.core.currentQuestion(me),
      feedback,
      endsAt: this.core.endsAt,
      startedAt: this.core.startedAt,
      roster: this.core.roster(),
      feed: this.core.feed,
      standings: this.core.phase === 'ended' ? this.core.standings() : null,
      stats: this.core.players.get(me)?.stats ?? { ...EMPTY_STATS },
      hostOnline: true,
      checking: this.view?.checking ?? false,
    };
  }

  answer(qid: string, response: AnswerResponse) {
    if (this.view.checking || this.ended) return;
    this.view = { ...this.view, checking: true };
    this.notify();
    void this.core.answer(this.opts.me.id, qid, response).then((out) => {
      if (!out.ok) {
        if (out.error && !['too_fast', 'busy', 'stale_question', 'game_over'].includes(out.error)) {
          toast(/fetch|network/i.test(out.error) ? "Couldn't reach the server. Check your connection and try again." : out.error, 'error');
        }
        this.refresh({ checking: false });
        return;
      }
      play(out.feedback!.correct ? 'correct' : 'wrong');
      this.refresh({ checking: false, feedback: out.feedback! });
      saveLocal(this.opts.saveKey, this.core.snapshot());
      this.loop();
    });
  }

  act(action: unknown) {
    play('click');
    this.core.action(this.opts.me.id, action);
    this.refresh();
    this.loop();
  }

  now() {
    return Date.now();
  }

  toLocal(ts: number) {
    return ts;
  }

  subscribe = (l: () => void) => {
    this.listeners.add(l);
    return () => this.listeners.delete(l);
  };

  getView = () => this.view;

  private notify() {
    this.listeners.forEach((l) => l());
  }
}
