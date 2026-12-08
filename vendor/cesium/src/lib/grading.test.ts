import { describe, it, expect } from 'vitest';
import { computeStudent, letterFor, gpaPoints, rollup, cellFor, type GAssignment, type GCategory, type GGrade } from './grading';

const NOW = new Date('2026-10-11T12:00:00Z').getTime();
const cats: GCategory[] = [
  { id: 'hw', name: 'Homework', weight: 40, drop_lowest: 0 },
  { id: 'test', name: 'Tests', weight: 60, drop_lowest: 0 },
];
const A = (id: string, cat: string | null, pts: number, due: string | null = null): GAssignment => ({
  id, category_id: cat, points_possible: pts, is_graded: true, status: 'published', due_at: due, created_at: '2026-09-01T00:00:00Z',
});
const G = (aid: string, points: number | null, status: string | null = null): GGrade => ({ assignment_id: aid, student_id: 's', points, status });

describe('grading', () => {
  it('weights categories', () => {
    const r = computeStudent('s', [A('a', 'hw', 10), A('b', 'test', 100)], cats, [G('a', 10), G('b', 50)], null, NOW);
    expect(r.percent).toBe(70); // 0.4*100 + 0.6*50
    expect(r.letter).toBe('C-');
  });

  it('re-normalizes when a category has no data', () => {
    const r = computeStudent('s', [A('a', 'hw', 10)], cats, [G('a', 9)], null, NOW);
    expect(r.percent).toBe(90);
  });

  it('counts past-due ungraded work as missing zero, ignores future ungraded', () => {
    const r = computeStudent('s', [A('a', 'hw', 10), A('b', 'hw', 10, '2026-10-01T00:00:00Z'), A('c', 'hw', 10, '2026-12-01T00:00:00Z')], cats, [G('a', 10)], null, NOW);
    expect(r.percent).toBe(50);
    expect(r.missingCount).toBe(1);
  });

  it('excused does not count', () => {
    const r = computeStudent('s', [A('a', 'hw', 10), A('b', 'hw', 10, '2026-10-01T00:00:00Z')], cats, [G('a', 8), G('b', null, 'excused')], null, NOW);
    expect(r.percent).toBe(80);
  });

  it('drops lowest', () => {
    const c: GCategory[] = [{ id: 'hw', name: 'HW', weight: 100, drop_lowest: 1 }];
    const r = computeStudent('s', [A('a', 'hw', 10), A('b', 'hw', 10), A('c', 'hw', 10)], c, [G('a', 2), G('b', 10), G('c', 8)], null, NOW);
    expect(r.percent).toBe(90);
  });

  it('falls back to total points when all weights are zero', () => {
    const c: GCategory[] = [{ id: 'x', name: 'X', weight: 0, drop_lowest: 0 }, { id: 'y', name: 'Y', weight: 0, drop_lowest: 0 }];
    const r = computeStudent('s', [A('a', 'x', 10), A('b', 'y', 30)], c, [G('a', 10), G('b', 15)], null, NOW);
    expect(r.percent).toBe(62.5);
  });

  it('includes uncategorized work', () => {
    const r = computeStudent('s', [A('a', null, 10)], [], [G('a', 7)], null, NOW);
    expect(r.percent).toBe(70);
  });

  it('pending cells are not counted', () => {
    expect(cellFor(A('a', 'hw', 10), undefined, NOW).state).toBe('pending');
  });

  it('letters, GPA and rollups', () => {
    expect(letterFor(96.5)).toBe('A');
    expect(letterFor(89.996)).toBe('A-'); // matches the 2-decimal displayed percent
    expect(letterFor(89.994)).toBe('B+');
    expect(letterFor(null)).toBe('—');
    expect(gpaPoints(91, false)).toBe(4);
    expect(gpaPoints(91, true)).toBe(5);
    expect(gpaPoints(65, true)).toBe(1);
    expect(rollup([90, 80, null, null])).toEqual({ s1: 85, s2: null, year: 85 });
  });
});
