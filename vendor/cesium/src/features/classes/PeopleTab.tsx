import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useMe } from '@/auth/AuthProvider';
import { useRoster, type RosterEntry } from '@/lib/queries';
import { supabase } from '@/lib/supabase';
import { Avatar } from '@/features/avatar/Avatar';
import { lookFromProfile, type ClassWithTeacher } from '@/lib/types';
import { useProfiles, UNKNOWN_LOOK } from '@/lib/useProfiles';
import { friendlyError } from '@/lib/errors';
import { toast } from '@/components/toast';
import { ConfirmDialog } from '@/components/Modal';
import { PageLoader } from '@/components/Spinner';
import { EmptyState, ErrorState } from '@/components/EmptyState';
import { ReportDialog } from '@/features/moderation/ReportDialog';
import { dateTime } from '@/lib/format';

export function MuteMenu({ classId, student, onDone }: { classId: string; student: RosterEntry; onDone: () => void }) {
  const muted = student.muted_until && new Date(student.muted_until).getTime() > Date.now();
  async function set(minutes: number) {
    const { error } = await supabase.rpc('ce_set_mute', { p_class: classId, p_user: student.id, p_minutes: minutes });
    if (error) return toast(friendlyError(error), 'error');
    toast(minutes === 0 ? `${student.display_name} unmuted` : `${student.display_name} muted`, 'success');
    onDone();
  }
  return muted ? (
    <button className="btn-ghost btn-sm" onClick={() => set(0)}>Unmute</button>
  ) : (
    <select
      className="field w-auto py-1.5 text-sm"
      value=""
      onChange={(e) => e.target.value && set(Number(e.target.value))}
      aria-label={`Mute ${student.display_name}`}
    >
      <option value="">Mute…</option>
      <option value="10">10 minutes</option>
      <option value="60">1 hour</option>
      <option value="1440">1 day</option>
      <option value="10080">1 week</option>
    </select>
  );
}

export function PeopleTab({ cls }: { cls: ClassWithTeacher }) {
  const me = useMe();
  const isTeacher = cls.teacher_id === me.id;
  const roster = useRoster(cls.id);
  const teacher = useProfiles([cls.teacher_id]);
  const qc = useQueryClient();
  const [removing, setRemoving] = useState<RosterEntry | null>(null);
  const [busy, setBusy] = useState(false);
  const [reporting, setReporting] = useState<string | null>(null);

  if (roster.isLoading) return <PageLoader />;
  if (roster.error) return <ErrorState error={friendlyError(roster.error)} />;
  const t = teacher.data?.get(cls.teacher_id);

  return (
    <div className="grid gap-10 lg:grid-cols-[320px_1fr]">
      <section>
        <h2 className="mb-4 text-2xl font-bold">Teacher</h2>
        <div className="flex items-center gap-4">
          <Avatar look={t?.look ?? UNKNOWN_LOOK} size={64} ring showMedal />
          <span className="text-xl font-bold">{cls.teacher_name}</span>
        </div>
        {isTeacher && (
          <div className="card mt-8 p-5">
            <p className="text-white/70">Students join with code</p>
            <p className="mt-1 select-all text-4xl font-bold tracking-[0.2em] text-cs-soft">{cls.code}</p>
          </div>
        )}
      </section>
      <section>
        <h2 className="mb-4 text-2xl font-bold">Students <span className="text-white/50">({roster.data!.length})</span></h2>
        {roster.data!.length === 0 ? (
          <EmptyState>No students yet. {isTeacher && `Share code ${cls.code} with your class.`}</EmptyState>
        ) : (
          <ul className="divide-y divide-white/10 rounded-xl border-2 border-white/10 bg-black/40">
            {roster.data!.map((s) => {
              const muted = s.muted_until && new Date(s.muted_until).getTime() > Date.now();
              return (
                <li key={s.id} className="flex flex-wrap items-center gap-4 px-4 py-3">
                  <Avatar look={lookFromProfile(s)} size={48} showMedal />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-lg font-bold">{s.display_name}{s.id === me.id && ' (you)'}</p>
                    {muted && <p className="text-xs font-bold text-amber-300">Muted until {dateTime(s.muted_until)}</p>}
                  </div>
                  {isTeacher ? (
                    <div className="flex items-center gap-2">
                      <MuteMenu classId={cls.id} student={s} onDone={() => qc.invalidateQueries({ queryKey: ['roster', cls.id] })} />
                      <button className="btn-ghost btn-sm text-red-300" onClick={() => setRemoving(s)}>Remove</button>
                    </div>
                  ) : s.id !== me.id ? (
                    <button className="text-sm text-white/50 underline hover:text-white" onClick={() => setReporting(s.id)}>Report</button>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
      </section>
      <ConfirmDialog
        open={!!removing}
        title={`Remove ${removing?.display_name}?`}
        body="They'll lose access to this class right away. Their past grades are kept and come back if they rejoin with the class code."
        confirmLabel="Remove"
        danger
        busy={busy}
        onClose={() => setRemoving(null)}
        onConfirm={async () => {
          setBusy(true);
          const { error } = await supabase.rpc('ce_remove_student', { p_class: cls.id, p_user: removing!.id });
          setBusy(false);
          if (error) return toast(friendlyError(error), 'error');
          setRemoving(null);
          void qc.invalidateQueries({ queryKey: ['roster', cls.id] });
        }}
      />
      {reporting && <ReportDialog classId={cls.id} kind="user" targetId={reporting} onClose={() => setReporting(null)} />}
    </div>
  );
}
