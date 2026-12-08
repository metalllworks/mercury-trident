import { useState } from 'react';
import { Link } from 'react-router';
import { useQueryClient } from '@tanstack/react-query';
import { useAuth, useMe } from '@/auth/AuthProvider';
import { Avatar } from '@/features/avatar/Avatar';
import { lookFromProfile } from '@/lib/types';
import { useMyClasses } from '@/lib/queries';
import { ClassThumb } from '@/components/Thumbs';
import { classTitle, ownClassTitle } from '@/lib/format';
import { Footer } from '@/components/Layout';
import { Spinner } from '@/components/Spinner';
import { ErrorState } from '@/components/EmptyState';
import { friendlyError } from '@/lib/errors';
import { supabase } from '@/lib/supabase';
import { toast } from '@/components/toast';
import { play } from '@/lib/sound';
import { CreateClassModal, JoinClassModal } from '@/features/classes/AddClassModals';
import { ScheduleAndWork } from '@/features/classes/Sections';

function DailyReward() {
  const me = useMe();
  const { refreshProfile } = useAuth();
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const today = new Date().toISOString().slice(0, 10);
  const claimed = me.last_daily_claim === today;
  if (me.role !== 'student') return null;
  return (
    <button
      disabled={claimed || busy}
      onClick={async () => {
        setBusy(true);
        const { data, error } = await supabase.rpc('ce_claim_daily_reward');
        setBusy(false);
        if (error) return toast(friendlyError(error), 'error');
        const r = data as { amount: number; streak: number };
        play('coin');
        toast(`+${r.amount} coins! ${r.streak > 1 ? `${r.streak}-day streak.` : 'Come back tomorrow for more.'}`, 'coin');
        await refreshProfile();
        void qc.invalidateQueries({ queryKey: ['inventory'] });
      }}
      className="btn rounded-xl border border-gold/70 bg-yellow-950/40 text-gold hover:bg-yellow-900/40 disabled:border-white/20 disabled:text-white/50"
    >
      {claimed ? `Daily reward claimed${me.daily_streak > 1 ? `, ${me.daily_streak}-day streak` : ''}` : busy ? 'Claiming…' : 'Claim daily coins'}
    </button>
  );
}

export function HomePage() {
  const me = useMe();
  const isTeacher = me.role === 'teacher';
  const classes = useMyClasses();
  const [adding, setAdding] = useState(false);

  return (
    <div>
      <header className="flex flex-wrap items-center gap-6 sm:gap-10">
        <Link to="/profile" aria-label="Your profile">
          <span className="hidden sm:inline-block"><Avatar look={lookFromProfile(me)} size={112} ring /></span>
          <span className="inline-block sm:hidden"><Avatar look={lookFromProfile(me)} size={96} ring /></span>
        </Link>
        <h1 className="min-w-0 flex-1 break-words text-3xl font-bold leading-tight sm:text-[46px]">Welcome back, {me.display_name}</h1>
        <DailyReward />
      </header>

      <div className="dotted-h mt-6" />

      <section aria-labelledby="classes-h" className="pt-5">
        <h2 id="classes-h" className="text-[34px] font-bold sm:text-[38px]">Your Classes</h2>
        {classes.isLoading ? (
          <div className="flex h-56 items-center"><Spinner /></div>
        ) : classes.error ? (
          <ErrorState error={friendlyError(classes.error)} onRetry={() => classes.refetch()} />
        ) : (
          <div className="mt-3 flex gap-6 overflow-x-auto pb-3 scrollbar-thin sm:gap-10">
            {classes.data!.map((c) => (
              <Link key={c.id} to={`/classes/${c.id}`} className="group w-[260px] shrink-0 sm:w-[300px]">
                <ClassThumb
                  color={c.display_color}
                  theme={c.theme}
                  name={c.name}
                  bannerUrl={c.banner_url}
                  className="aspect-[348/195] w-full transition group- group-hover:brightness-110"
                />
                <p className="mt-3 truncate text-xl leading-tight sm:text-[22px]">
                  {isTeacher ? ownClassTitle(c.period) : classTitle(c.teacher_name, c.period)}
                </p>
              </Link>
            ))}
            <button onClick={() => setAdding(true)} className="group w-[150px] shrink-0 text-left sm:w-[168px]">
              <div className="tile-outline aspect-square w-full text-7xl font-extralight text-white/60 group-hover:text-white">+</div>
              <p className="mt-3 text-xl sm:text-[22px]">Add a class</p>
            </button>
          </div>
        )}
      </section>

      <div className="dotted-h mt-2 mb-5" />
      <ScheduleAndWork />
      <Footer />

      {isTeacher ? <CreateClassModal open={adding} onClose={() => setAdding(false)} /> : <JoinClassModal open={adding} onClose={() => setAdding(false)} />}
    </div>
  );
}
