import type { AvatarLook } from '@/lib/types';
import type { ToastTone } from '@/components/toast';

export interface PublicQuestion {
  id: string;
  kind: 'mc' | 'tf' | 'typed';
  prompt: string;
  image_url: string | null;
  choices: string[];
  time_limit: number;
}

export interface QuestionKeyData {
  correct_choices: number[];
  accepted_answers: string[];
  explanation: string;
}

export type AnswerResponse = { choice: number } | { text: string };

export interface CheckResult {
  correct: boolean;
  correct_choices: number[] | null;
  accepted_answers: string[] | null;
  explanation: string | null;
}

export interface Feedback extends CheckResult {
  qid: string;
  response: AnswerResponse;
  streak: number;
  /** extra text from the mode, e.g. "+4 energy" */
  reward?: string;
}

export interface PlayerInfo {
  id: string;
  name: string;
  look: AvatarLook;
  isBot?: boolean;
  /** bots only: chance of answering correctly */
  skill?: number;
}

export interface PlayerStats {
  answered: number;
  correct: number;
  streak: number;
  bestStreak: number;
}

export interface CorePlayer extends PlayerInfo {
  joinedAt: number;
  connected: boolean;
  lastSeen: number;
  stats: PlayerStats;
}

export interface Notice {
  text: string;
  tone: ToastTone;
}

export interface FeedItem {
  id: number;
  text: string;
  at: number;
}

export interface GameSettings {
  /** game length in ms (0 = no limit) */
  durationMs: number;
  /** solo: minimum questions to answer before the game can end */
  goalAnswers?: number;
  [key: string]: unknown;
}

export interface Standing {
  id: string;
  score: number;
  /** pretty value e.g. "$12.4K" */
  label: string;
  team?: string;
  eliminated?: boolean;
}

export interface ModeCtx {
  now: number;
  rng: () => number;
  players: Map<string, CorePlayer>;
  settings: GameSettings;
  questionIds: string[];
  question(qid: string): PublicQuestion | undefined;
  notify(pid: string, text: string, tone?: ToastTone): void;
  feed(text: string): void;
  /** Mark a player's private view as changed. */
  touch(pid: string): void;
  /** Ask the core to give this player a question now (personal flow). */
  release(pid: string): void;
  /** Solo games: the human player id */
  humanId: string | null;
  /** Live Play host only: answer key (for reveals). */
  key(qid: string): QuestionKeyData | undefined;
  /** Has this player answered every question at least once? */
  allSeen(pid: string): boolean;
}

export interface AnswerCtx extends ModeCtx {
  qid: string;
  elapsedMs: number;
  streak: number;
}

/**
 * A game mode. Pure logic over a mutable state object; no I/O.
 * The same module runs in Live Play (host browser) and Solo Play (student browser).
 */
export interface ModeModule<S = unknown, Pub = unknown, Priv = unknown, Action = unknown> {
  id: string;
  flow: 'personal' | 'synced';
  init(ctx: ModeCtx): S;
  addPlayer(s: S, pid: string, ctx: ModeCtx): void;
  /** personal flow: called after every checked answer */
  onAnswer?(s: S, pid: string, correct: boolean, ctx: AnswerCtx): string | void;
  /** synced flow: answer to the current shared question */
  onSyncedAnswer?(s: S, pid: string, qid: string, correct: boolean, ctx: AnswerCtx): void;
  onAction?(s: S, pid: string, action: Action, ctx: ModeCtx): void;
  /** may this player answer right now? (false while choosing a reward, eliminated, etc.) */
  canAnswer?(s: S, pid: string, ctx: ModeCtx): boolean;
  /** personal flow: override which question comes next (return undefined for the default scheduler) */
  nextQuestion?(s: S, pid: string, ctx: ModeCtx): string | null | undefined;
  /** returns true when public state changed */
  tick?(s: S, ctx: ModeCtx): boolean;
  isOver?(s: S, ctx: ModeCtx): boolean;
  pub(s: S, ctx: ModeCtx): Pub;
  priv(s: S, pid: string, ctx: ModeCtx): Priv;
  standings(s: S, ctx: ModeCtx): Standing[];
  /** solo bots: resolve pending choices etc. */
  botAct?(s: S, botId: string, ctx: ModeCtx): void;
  /** synced flow: id of the question everyone is answering now (or null) */
  syncedQuestion?(s: S): { qid: string; startedAt: number } | null;
}

/** What a player's screen needs (same shape for live and solo). */
export interface PlayerView<Pub = unknown, Priv = unknown> {
  phase: 'connecting' | 'lobby' | 'playing' | 'ended';
  mode: string;
  me: string;
  pub: Pub | null;
  priv: Priv | null;
  question: PublicQuestion | null;
  feedback: Feedback | null;
  endsAt: number | null;
  startedAt: number | null;
  roster: Record<string, PlayerInfo>;
  feed: FeedItem[];
  standings: Standing[] | null;
  stats: PlayerStats;
  hostOnline: boolean;
  /** answer submitted, waiting for the result */
  checking: boolean;
}

export const EMPTY_STATS: PlayerStats = { answered: 0, correct: 0, streak: 0, bestStreak: 0 };
