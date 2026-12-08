import { useMemo } from 'react';
import { useAuth } from '@/auth/AuthProvider';
import { useAssignments, useLiveSessions, useMyClasses, useMyWork, type WorkItem } from '@/lib/queries';
import type { Assignment, ClassWithTeacher } from '@/lib/types';
import { modeInfo } from '@/games/catalog';

export interface ScheduledItem {
  key: string;
  kind: 'live' | 'assignment';
  title: string;
  mode: string;
  when: string | null;
  status: 'live' | 'scheduled' | 'locked';
  href: string;
  classId: string;
  cls?: ClassWithTeacher;
}

/** Scheduled activities across my classes (or one class). */
export function useScheduled(classId?: string) {
  const { isTeacher } = useAuth();
  const classes = useMyClasses();
  const ids = useMemo(() => {
    const all = classes.data?.map((c) => c.id);
    return classId ? all?.filter((id) => id === classId) : all;
  }, [classes.data, classId]);
  const live = useLiveSessions(ids);
  const assignments = useAssignments(ids);

  const items = useMemo<ScheduledItem[] | undefined>(() => {
    if (!live.data || !assignments.data || !classes.data) return undefined;
    const byId = new Map(classes.data.map((c) => [c.id, c]));
    const now = Date.now();
    const out: ScheduledItem[] = [];
    for (const s of live.data) {
      if (!['lobby', 'running', 'scheduled'].includes(s.status)) continue;
      out.push({
        key: `live-${s.id}`,
        kind: 'live',
        title: s.title,
        mode: s.mode,
        when: s.status === 'scheduled' ? s.scheduled_for : s.started_at ?? s.created_at,
        status: s.status === 'scheduled' ? 'scheduled' : 'live',
        href: isTeacher ? `/host/${s.id}` : `/play/live/${s.id}`,
        classId: s.class_id,
        cls: byId.get(s.class_id),
      });
    }
    for (const a of assignments.data) {
      if (a.play_type === 'live') continue;
      if (a.status !== 'published' || !a.open_at || new Date(a.open_at).getTime() <= now) continue;
      out.push({
        key: `asg-${a.id}`,
        kind: 'assignment',
        title: a.title,
        mode: a.mode,
        when: a.open_at,
        status: 'locked',
        href: `/assignments/${a.id}`,
        classId: a.class_id,
        cls: byId.get(a.class_id),
      });
    }
    return out.sort((x, y) => {
      if (x.status === 'live' && y.status !== 'live') return -1;
      if (y.status === 'live' && x.status !== 'live') return 1;
      return (x.when ?? '').localeCompare(y.when ?? '');
    });
  }, [live.data, assignments.data, classes.data, isTeacher]);

  return { items, isLoading: classes.isLoading || live.isLoading || assignments.isLoading, error: classes.error ?? live.error ?? assignments.error };
}

export interface ClassworkRow {
  key: string;
  title: string;
  subtitle: string;
  href: string;
  status?: WorkItem['status'];
  due: string | null;
  mode: string;
  playType: string;
}

/** Classwork list: students see what's left to do; teachers see what they've assigned. */
export function useClasswork(classId?: string, opts: { includeDone?: boolean } = {}) {
  const { isTeacher } = useAuth();
  const work = useMyWork();
  const classes = useMyClasses();
  const ids = useMemo(() => (isTeacher ? (classId ? [classId] : classes.data?.map((c) => c.id)) : undefined), [isTeacher, classId, classes.data]);
  const teacherAssignments = useAssignments(ids);

  const rows = useMemo<ClassworkRow[] | undefined>(() => {
    if (isTeacher) {
      if (!teacherAssignments.data || !classes.data) return undefined;
      const byId = new Map(classes.data.map((c) => [c.id, c]));
      return teacherAssignments.data
        .filter((a: Assignment) => a.play_type !== 'live')
        .map((a) => ({
          key: a.id,
          title: a.title,
          subtitle: byId.get(a.class_id)?.name ?? '',
          href: `/assignments/${a.id}`,
          due: a.due_at,
          mode: a.mode,
          playType: a.play_type,
        }));
    }
    if (!work.items) return undefined;
    return work.items
      .filter((w) => (classId ? w.assignment.class_id === classId : true))
      .filter((w) => opts.includeDone || ['todo', 'in_progress', 'missing'].includes(w.status))
      .map((w) => ({
        key: w.assignment.id,
        title: w.assignment.title,
        subtitle: w.cls?.teacher_name ?? '',
        href: `/assignments/${w.assignment.id}`,
        status: w.status,
        due: w.assignment.due_at,
        mode: w.assignment.mode,
        playType: w.assignment.play_type,
      }));
  }, [isTeacher, teacherAssignments.data, classes.data, work.items, classId, opts.includeDone]);

  return {
    rows,
    isLoading: isTeacher ? teacherAssignments.isLoading || classes.isLoading : work.isLoading,
    error: isTeacher ? teacherAssignments.error ?? classes.error : work.error,
  };
}

export function scheduledLabel(item: ScheduledItem): string {
  return `${modeInfo(item.mode).name}`;
}
