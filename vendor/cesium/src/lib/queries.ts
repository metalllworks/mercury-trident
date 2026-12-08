import { useEffect, useMemo } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { supabase } from './supabase';
import { assignClassColors } from './colors';
import type { Assignment, Attempt, ClassRow, ClassWithTeacher, LiveSession, Profile } from './types';
import { useAuth } from '@/auth/AuthProvider';

function check<T>(res: { data: T | null; error: unknown }): T {
  if (res.error) throw res.error;
  return res.data as T;
}

// ---------------------------------------------------------------------------
// Classes
// ---------------------------------------------------------------------------
export function useMyClasses() {
  const { profile } = useAuth();
  const uid = profile?.id;
  const isTeacher = profile?.role === 'teacher';
  return useQuery({
    queryKey: ['my-classes', uid],
    enabled: !!uid,
    queryFn: async (): Promise<ClassWithTeacher[]> => {
      let classes: ClassRow[];
      if (isTeacher) {
        classes = check(await supabase.from('ce_classes').select('*').eq('teacher_id', uid!).is('archived_at', null));
      } else {
        const rows = check(await supabase.from('ce_class_members').select('class_id, classes(*)').eq('user_id', uid!));
        classes = rows
          .map((r) => r.classes as unknown as ClassRow | null)
          .filter((c): c is ClassRow => !!c && !c.archived_at);
      }
      const teacherIds = [...new Set(classes.map((c) => c.teacher_id))];
      const [teachers, visits] = await Promise.all([
        teacherIds.length
          ? supabase.from('ce_profiles').select('id, display_name').in('id', teacherIds).then(check)
          : Promise.resolve([] as { id: string; display_name: string }[]),
        supabase.from('ce_class_visits').select('class_id, visited_at').then(check),
      ]);
      const names = new Map(teachers.map((t) => [t.id, t.display_name]));
      const visited = new Map(visits.map((v) => [v.class_id, v.visited_at]));
      const colors = assignClassColors(classes);
      return classes
        .map((c) => ({
          ...c,
          teacher_name: names.get(c.teacher_id) ?? 'Teacher',
          visited_at: visited.get(c.id) ?? null,
          display_color: colors.get(c.id) ?? c.color,
        }))
        .sort((a, b) => (b.visited_at ?? b.created_at).localeCompare(a.visited_at ?? a.created_at));
    },
    staleTime: 30_000,
  });
}

export function useClassFromList(classId: string | undefined) {
  const q = useMyClasses();
  return { ...q, cls: q.data?.find((c) => c.id === classId) ?? null };
}

export interface RosterEntry extends Pick<Profile, 'id' | 'display_name' | 'avatar_color' | 'equipped_head' | 'equipped_face' | 'equipped_body' | 'equipped_background' | 'equipped_medal' | 'photo'> {
  joined_at: string;
  muted_until: string | null;
}

export function useRoster(classId: string | undefined) {
  return useQuery({
    queryKey: ['roster', classId],
    enabled: !!classId,
    queryFn: async (): Promise<RosterEntry[]> => {
      const members = check(await supabase.from('ce_class_members').select('user_id, joined_at, muted_until').eq('class_id', classId!));
      if (!members.length) return [];
      const profiles = check(
        await supabase
          .from('ce_profiles')
          .select('id, display_name, avatar_color, equipped_head, equipped_face, equipped_body, equipped_background, equipped_medal, photo')
          .in('id', members.map((m) => m.user_id)),
      );
      const byId = new Map(profiles.map((p) => [p.id, p]));
      return members
        .map((m) => {
          const p = byId.get(m.user_id);
          if (!p) return null;
          return { ...p, joined_at: m.joined_at, muted_until: m.muted_until };
        })
        .filter((x): x is RosterEntry => !!x)
        .sort((a, b) => a.display_name.localeCompare(b.display_name));
    },
  });
}

// ---------------------------------------------------------------------------
// Assignments / attempts / live sessions
// ---------------------------------------------------------------------------
export function useAssignments(classIds: string[] | undefined) {
  const key = (classIds ?? []).slice().sort().join(',');
  return useQuery({
    queryKey: ['assignments', key],
    enabled: !!classIds,
    queryFn: async (): Promise<Assignment[]> => {
      if (!classIds!.length) return [];
      return check(
        await supabase.from('ce_assignments').select('*').in('class_id', classIds!).order('created_at', { ascending: false }).limit(500),
      );
    },
    staleTime: 20_000,
  });
}

export function useMyAttempts() {
  const { profile } = useAuth();
  return useQuery({
    queryKey: ['my-attempts', profile?.id],
    enabled: !!profile && profile.role === 'student',
    queryFn: async (): Promise<Attempt[]> =>
      check(await supabase.from('ce_attempts').select('*').eq('user_id', profile!.id).order('started_at', { ascending: false }).limit(1000)),
    staleTime: 15_000,
  });
}

export function useLiveSessions(classIds: string[] | undefined, opts: { includeEnded?: boolean } = {}) {
  const qc = useQueryClient();
  const key = (classIds ?? []).slice().sort().join(',');
  const query = useQuery({
    queryKey: ['live-sessions', key, !!opts.includeEnded],
    enabled: !!classIds,
    queryFn: async (): Promise<LiveSession[]> => {
      if (!classIds!.length) return [];
      let q = supabase.from('ce_live_sessions').select('*').in('class_id', classIds!);
      if (!opts.includeEnded) q = q.in('status', ['scheduled', 'lobby', 'running']);
      return check(await q.order('created_at', { ascending: false }).limit(200));
    },
    staleTime: 10_000,
  });

  // Live updates: someone starts/schedules/ends a game in one of my classes.
  useEffect(() => {
    if (!classIds || classIds.length === 0) return;
    const ch = supabase
      .channel(`live-sessions-${key.slice(0, 60)}-${Math.random().toString(36).slice(2, 8)}`)
      .on('postgres_changes', { event: '*', schema: 'public', table: 'ce_live_sessions' }, (payload) => {
        const row = (payload.new ?? payload.old) as Partial<LiveSession>;
        if (!row.class_id || classIds.includes(row.class_id)) {
          void qc.invalidateQueries({ queryKey: ['live-sessions'] });
        }
      })
      .subscribe();
    return () => {
      void supabase.removeChannel(ch);
    };
  }, [key, qc]); // eslint-disable-line react-hooks/exhaustive-deps

  return query;
}

export type WorkStatus = 'todo' | 'in_progress' | 'done' | 'late' | 'missing' | 'locked' | 'closed';

export interface WorkItem {
  assignment: Assignment;
  cls: ClassWithTeacher | undefined;
  status: WorkStatus;
  best: number | null;
  attempts: number;
}

/** Student's classwork with status derived from their attempts. */
export function useMyWork() {
  const classes = useMyClasses();
  const classIds = useMemo(() => classes.data?.map((c) => c.id), [classes.data]);
  const assignments = useAssignments(classIds);
  const attempts = useMyAttempts();

  const items = useMemo<WorkItem[] | undefined>(() => {
    if (!assignments.data || !classes.data) return undefined;
    const now = Date.now();
    const byClass = new Map(classes.data.map((c) => [c.id, c]));
    const myAttempts = attempts.data ?? [];
    return assignments.data
      .filter((a) => a.play_type !== 'live')
      .map((a) => {
        const mine = myAttempts.filter((t) => t.assignment_id === a.id);
        const submitted = mine.filter((t) => t.status === 'submitted');
        const best = submitted.length ? Math.max(...submitted.map((t) => Number(t.percent ?? 0))) : null;
        const open = !a.open_at || new Date(a.open_at).getTime() <= now;
        const pastDue = !!a.due_at && new Date(a.due_at).getTime() < now;
        const allowLate = (a.settings as Record<string, unknown> | null)?.allow_late !== false;
        let status: WorkStatus;
        if (!open) status = 'locked';
        else if (submitted.length) status = submitted.some((t) => !t.is_late) ? 'done' : 'late';
        else if (mine.some((t) => t.status === 'in_progress')) status = pastDue && !allowLate ? 'closed' : 'in_progress';
        else if (pastDue) status = allowLate ? 'missing' : 'closed';
        else status = 'todo';
        return { assignment: a, cls: byClass.get(a.class_id), status, best, attempts: submitted.length };
      })
      .sort((x, y) => {
        const dx = x.assignment.due_at ?? '9999';
        const dy = y.assignment.due_at ?? '9999';
        return dx.localeCompare(dy);
      });
  }, [assignments.data, classes.data, attempts.data]);

  return {
    items,
    isLoading: classes.isLoading || assignments.isLoading || attempts.isLoading,
    error: classes.error ?? assignments.error ?? attempts.error,
    classes: classes.data,
  };
}

/** Subscribe to a postgres_changes stream and invalidate query keys on change. */
export function useRealtimeInvalidate(
  name: string,
  table: string,
  filter: string | undefined,
  keys: unknown[][],
  enabled = true,
) {
  const qc = useQueryClient();
  const keyStr = JSON.stringify(keys);
  useEffect(() => {
    if (!enabled) return;
    const ch = supabase
      .channel(`${name}-${Math.random().toString(36).slice(2, 8)}`)
      .on('postgres_changes', { event: '*', schema: 'public', table, ...(filter ? { filter } : {}) }, () => {
        for (const k of JSON.parse(keyStr) as unknown[][]) void qc.invalidateQueries({ queryKey: k });
      })
      .subscribe();
    return () => {
      void supabase.removeChannel(ch);
    };
  }, [name, table, filter, keyStr, enabled, qc]);
}
