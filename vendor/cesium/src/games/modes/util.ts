import type { ModeCtx, Standing } from '../engine/types';

export function nameOf(ctx: ModeCtx, pid: string): string {
  return ctx.players.get(pid)?.name ?? 'Someone';
}

/** Build sorted standings from a score map. */
export function standingsFrom(
  scores: Record<string, number>,
  label: (n: number) => string,
  extra?: (pid: string) => Partial<Standing>,
): Standing[] {
  return Object.entries(scores)
    .map(([id, score]) => ({ id, score, label: label(score), ...(extra?.(id) ?? {}) }))
    .sort((a, b) => b.score - a.score);
}

/** Top N + the requesting player's rank, for compact leaderboards. */
export function top(standings: Standing[], n = 8): Standing[] {
  return standings.slice(0, n);
}

export function rankOf(standings: Standing[], pid: string): number {
  const i = standings.findIndex((s) => s.id === pid);
  return i === -1 ? standings.length : i + 1;
}

export function clamp(n: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, n));
}

/** Solo games: questions the student must answer before the game can end. */
export function goalAnswers(ctx: ModeCtx, fallback = 15): number {
  return Math.max(ctx.questionIds.length, Number(ctx.settings.goalAnswers ?? fallback));
}
