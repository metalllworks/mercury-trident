import { useQuery } from '@tanstack/react-query';
import { supabase } from '@/lib/supabase';
import type { Assignment, Grade, GradeCategory, GradingPeriod } from '@/lib/types';
import type { GAssignment } from '@/lib/grading';

export interface GradebookData {
  assignments: Assignment[];
  categories: GradeCategory[];
  periods: GradingPeriod[];
  grades: Grade[];
}

/** Everything the grade math needs for one class (RLS limits students to their own grades). */
export function useGradebookData(classId: string | undefined, studentId?: string) {
  return useQuery({
    queryKey: ['gradebook', classId, studentId ?? 'all'],
    enabled: !!classId,
    queryFn: async (): Promise<GradebookData> => {
      const [a, c, p] = await Promise.all([
        supabase.from('ce_assignments').select('*').eq('class_id', classId!).eq('status', 'published').eq('is_graded', true).order('due_at', { ascending: true, nullsFirst: false }).order('created_at'),
        supabase.from('ce_grade_categories').select('*').eq('class_id', classId!).order('position'),
        supabase.from('ce_grading_periods').select('*').eq('class_id', classId!).order('position'),
      ]);
      if (a.error) throw a.error;
      if (c.error) throw c.error;
      if (p.error) throw p.error;
      const ids = a.data.map((x) => x.id);
      let grades: Grade[] = [];
      for (let i = 0; i < ids.length; i += 150) {
        let q = supabase.from('ce_grades').select('*').in('assignment_id', ids.slice(i, i + 150));
        if (studentId) q = q.eq('student_id', studentId);
        const g = await q;
        if (g.error) throw g.error;
        grades = grades.concat(g.data);
      }
      return { assignments: a.data, categories: c.data, periods: p.data, grades };
    },
  });
}

export const toG = (a: Assignment): GAssignment => ({
  id: a.id, category_id: a.category_id, points_possible: Number(a.points_possible), is_graded: a.is_graded,
  status: a.status, due_at: a.due_at, open_at: a.open_at, created_at: a.created_at,
});

export const gGrades = (gs: Grade[]) => gs.map((g) => ({ assignment_id: g.assignment_id, student_id: g.student_id, points: g.points === null ? null : Number(g.points), status: g.status }));
export const gCats = (cs: GradeCategory[]) => cs.map((c) => ({ id: c.id, name: c.name, weight: Number(c.weight), drop_lowest: c.drop_lowest }));
