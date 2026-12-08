import { shuffle } from '@/lib/random';

/**
 * Per-player question picker for personal-flow games.
 * Every question is shown once (in order) before any repeats; after that,
 * questions the player missed come back more often, and never twice in a row.
 */
export class QuestionScheduler {
  private order: string[];
  private seen = new Set<string>();
  private wrong = new Map<string, number>();
  private last: string | null = null;

  constructor(questionIds: string[], rng: () => number, keepOrder = false) {
    this.order = keepOrder ? [...questionIds] : shuffle(questionIds, rng);
  }

  get unseenCount(): number {
    return this.order.filter((q) => !this.seen.has(q)).length;
  }

  get allSeen(): boolean {
    return this.unseenCount === 0;
  }

  next(rng: () => number): string | null {
    if (this.order.length === 0) return null;
    const unseen = this.order.find((q) => !this.seen.has(q));
    if (unseen) return unseen;
    const pool = this.order.length > 1 ? this.order.filter((q) => q !== this.last) : this.order;
    const weights = pool.map((q) => 1 + 2 * (this.wrong.get(q) ?? 0));
    const total = weights.reduce((a, b) => a + b, 0);
    let r = rng() * total;
    for (let i = 0; i < pool.length; i++) {
      r -= weights[i]!;
      if (r < 0) return pool[i]!;
    }
    return pool[pool.length - 1]!;
  }

  record(qid: string, correct: boolean) {
    this.seen.add(qid);
    this.last = qid;
    if (!correct) this.wrong.set(qid, (this.wrong.get(qid) ?? 0) + 1);
    else if (this.wrong.has(qid)) this.wrong.set(qid, Math.max(0, this.wrong.get(qid)! - 1));
  }

  /** Mark questions already answered (resuming a solo attempt). */
  markSeen(qids: Iterable<string>) {
    for (const q of qids) this.seen.add(q);
  }

  /** Speed Run: questions that still need a correct answer */
  setRemaining(qids: string[]) {
    this.order = qids;
  }

  toJSON() {
    return { order: this.order, seen: [...this.seen], wrong: [...this.wrong], last: this.last };
  }

  static fromJSON(j: ReturnType<QuestionScheduler['toJSON']>): QuestionScheduler {
    const s = new QuestionScheduler([], () => 0, true);
    s.order = j.order;
    s.seen = new Set(j.seen);
    s.wrong = new Map(j.wrong);
    s.last = j.last;
    return s;
  }
}
