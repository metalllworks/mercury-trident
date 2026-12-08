/**
 * Skyward-style grade math. Pure functions so the teacher gradebook and the
 * student "My Grades" view always agree, and so it can be unit tested.
 */

export interface GAssignment {
  id: string;
  category_id: string | null;
  points_possible: number;
  is_graded: boolean;
  status: string;
  due_at: string | null;
  open_at?: string | null;
  created_at: string;
}
export interface GCategory {
  id: string;
  name: string;
  weight: number;
  drop_lowest: number;
}
export interface GGrade {
  assignment_id: string;
  student_id: string;
  points: number | null;
  status: string | null;
}
export interface GPeriod {
  id: string;
  name: string;
  starts_on: string;
  ends_on: string;
  position: number;
}

export type CellState = 'graded' | 'missing' | 'excused' | 'pending' | 'late' | 'incomplete';

export interface Cell {
  points: number | null;
  possible: number;
  percent: number | null;
  state: CellState;
  counts: boolean;
}

export interface CategoryResult {
  id: string;
  name: string;
  weight: number;
  earned: number;
  possible: number;
  percent: number | null;
  count: number;
}

export interface StudentResult {
  percent: number | null;
  letter: string;
  categories: CategoryResult[];
  missingCount: number;
}

/** The date used to place an assignment in a grading period. */
export function assignmentDate(a: GAssignment): string {
  return a.due_at ?? a.open_at ?? a.created_at;
}

export function inPeriod(a: GAssignment, p: GPeriod | null): boolean {
  if (!p) return true;
  const d = assignmentDate(a).slice(0, 10);
  return d >= p.starts_on && d <= p.ends_on;
}

/** Resolve a single gradebook cell. */
export function cellFor(a: GAssignment, g: GGrade | undefined, now: number): Cell {
  const possible = Number(a.points_possible) || 0;
  const status = g?.status ?? null;
  const pts = g?.points === null || g?.points === undefined ? null : Number(g.points);

  if (status === 'excused') {
    return { points: pts, possible, percent: null, state: 'excused', counts: false };
  }
  if (pts !== null) {
    const state: CellState = status === 'late' ? 'late' : status === 'incomplete' ? 'incomplete' : status === 'missing' ? 'missing' : 'graded';
    return { points: pts, possible, percent: possible > 0 ? (pts / possible) * 100 : null, state, counts: possible > 0 || pts > 0 };
  }
  const pastDue = a.due_at !== null && new Date(a.due_at).getTime() < now;
  if (status === 'missing' || pastDue) {
    return { points: 0, possible, percent: 0, state: 'missing', counts: possible > 0 };
  }
  return { points: null, possible, percent: null, state: 'pending', counts: false };
}

/** Letter grade with +/- */
export function letterFor(percent: number | null): string {
  if (percent === null || Number.isNaN(percent)) return '—';
  const p = Math.round(percent * 100) / 100;
  if (p >= 97) return 'A+';
  if (p >= 93) return 'A';
  if (p >= 90) return 'A-';
  if (p >= 87) return 'B+';
  if (p >= 83) return 'B';
  if (p >= 80) return 'B-';
  if (p >= 77) return 'C+';
  if (p >= 73) return 'C';
  if (p >= 70) return 'C-';
  if (p >= 67) return 'D+';
  if (p >= 63) return 'D';
  if (p >= 60) return 'D-';
  return 'F';
}

/** 4.0 scale; AP/DC classes add +1.0 for C- or better. */
export function gpaPoints(percent: number | null, weighted: boolean): number | null {
  if (percent === null) return null;
  const letter = letterFor(percent)[0];
  const base = letter === 'A' ? 4 : letter === 'B' ? 3 : letter === 'C' ? 2 : letter === 'D' ? 1 : 0;
  return weighted && base >= 2 ? base + 1 : base;
}

export function computeStudent(
  studentId: string,
  assignments: GAssignment[],
  categories: GCategory[],
  grades: GGrade[],
  period: GPeriod | null,
  now: number = Date.now(),
): StudentResult {
  const gradeMap = new Map<string, GGrade>();
  for (const g of grades) if (g.student_id === studentId) gradeMap.set(g.assignment_id, g);

  const relevant = assignments.filter((a) => a.is_graded && a.status === 'published' && inPeriod(a, period));
  const byCat = new Map<string, Cell[]>();
  let missingCount = 0;
  for (const a of relevant) {
    const cell = cellFor(a, gradeMap.get(a.id), now);
    if (cell.state === 'missing') missingCount += 1;
    if (!cell.counts) continue;
    const key = a.category_id ?? '__none__';
    const list = byCat.get(key) ?? [];
    list.push(cell);
    byCat.set(key, list);
  }

  const cats: CategoryResult[] = [];
  const allCats: GCategory[] = [...categories];
  if (byCat.has('__none__')) allCats.push({ id: '__none__', name: 'Uncategorized', weight: 0, drop_lowest: 0 });

  for (const c of allCats) {
    let cells = byCat.get(c.id) ?? [];
    if (c.drop_lowest > 0 && cells.length > c.drop_lowest) {
      cells = [...cells]
        .sort((x, y) => (x.percent ?? 0) - (y.percent ?? 0))
        .slice(c.drop_lowest);
    }
    const earned = cells.reduce((s, x) => s + (x.points ?? 0), 0);
    const possible = cells.reduce((s, x) => s + x.possible, 0);
    cats.push({
      id: c.id,
      name: c.name,
      weight: Number(c.weight) || 0,
      earned,
      possible,
      percent: possible > 0 ? (earned / possible) * 100 : cells.length > 0 ? 100 : null,
      count: cells.length,
    });
  }

  const withData = cats.filter((c) => c.percent !== null);
  const weightSum = withData.reduce((s, c) => s + c.weight, 0);
  let percent: number | null = null;
  if (withData.length > 0) {
    if (weightSum > 0) {
      percent = withData.reduce((s, c) => s + c.weight * (c.percent ?? 0), 0) / weightSum;
    } else {
      const earned = withData.reduce((s, c) => s + c.earned, 0);
      const possible = withData.reduce((s, c) => s + c.possible, 0);
      percent = possible > 0 ? (earned / possible) * 100 : null;
    }
  }
  if (percent !== null) percent = Math.round(percent * 100) / 100;
  return { percent, letter: letterFor(percent), categories: cats, missingCount };
}

/** Semester = average of its two quarters (whichever exist); Year = average of semesters. */
export function rollup(quarters: (number | null)[]): { s1: number | null; s2: number | null; year: number | null } {
  const avg = (xs: (number | null)[]) => {
    const v = xs.filter((x): x is number => x !== null);
    return v.length ? Math.round((v.reduce((a, b) => a + b, 0) / v.length) * 100) / 100 : null;
  };
  const s1 = avg([quarters[0] ?? null, quarters[1] ?? null]);
  const s2 = avg([quarters[2] ?? null, quarters[3] ?? null]);
  return { s1, s2, year: avg([s1, s2]) };
}

export function currentPeriod(periods: GPeriod[], now: number = Date.now()): GPeriod | null {
  const today = new Date(now).toISOString().slice(0, 10);
  const sorted = [...periods].sort((a, b) => a.position - b.position);
  return sorted.find((p) => today >= p.starts_on && today <= p.ends_on) ?? sorted[sorted.length - 1] ?? null;
}

export function gradeColor(percent: number | null): string {
  if (percent === null) return '#a99893';
  if (percent >= 90) return '#22c55e';
  if (percent >= 80) return '#84cc16';
  if (percent >= 70) return '#f59e0b';
  if (percent >= 60) return '#f97316';
  return '#ef4444';
}
