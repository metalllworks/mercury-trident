import { useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { useQuery } from '@tanstack/react-query';
import clsx from 'clsx';
import { supabase } from '@/lib/supabase';
import { useMe } from '@/auth/AuthProvider';
import { friendlyError } from '@/lib/errors';
import { timeAgo } from '@/lib/format';
import { toast } from '@/components/toast';
import { PageLoader } from '@/components/Spinner';
import { EmptyState, ErrorState } from '@/components/EmptyState';
import { Footer } from '@/components/Layout';
import { shade } from '@/lib/colors';
import type { QuestionSet } from '@/lib/types';
import { Globe } from 'lucide-react';
import { Ico } from '@/components/icons';

export function useMySets() {
  const me = useMe();
  return useQuery({
    queryKey: ['my-sets', me.id],
    queryFn: async () => {
      const { data, error } = await supabase.from('ce_question_sets').select('*').eq('owner_id', me.id).order('updated_at', { ascending: false });
      if (error) throw error;
      return data;
    },
  });
}

export function SetCard({ set, to, children }: { set: QuestionSet; to?: string; children?: React.ReactNode }) {
  const body = (
    <>
      <div className="flex h-24 items-end p-3" style={{ background: shade(set.color, -15) }}>
        <span className="rounded-full bg-black/40 px-2 py-0.5 text-xs font-bold">{set.question_count} question{set.question_count === 1 ? '' : 's'}</span>
        {set.is_public && <span className="ml-2 rounded-full bg-black/40 px-2 py-0.5 text-xs font-bold"><Ico icon={Globe} size={12} className="mr-1" />Public</span>}
      </div>
      <div className="p-3">
        <p className="truncate text-lg font-bold">{set.title}</p>
        <p className="truncate text-sm text-white/60">{set.subject || 'No subject'}, updated {timeAgo(set.updated_at)}</p>
        {children}
      </div>
    </>
  );
  return to ? (
    <Link to={to} className="block overflow-hidden rounded-xl border-2 border-white/10 bg-black/60 transition hover:border-cs-soft">{body}</Link>
  ) : (
    <div className="overflow-hidden rounded-xl border-2 border-white/10 bg-black/60">{body}</div>
  );
}

export function PublicLibrary({ onPick }: { onPick?: (set: QuestionSet) => void }) {
  const me = useMe();
  const [search, setSearch] = useState('');
  const [term, setTerm] = useState('');
  const navigate = useNavigate();
  const lib = useQuery({
    queryKey: ['public-sets', term],
    queryFn: async () => {
      let q = supabase.from('ce_question_sets').select('*').eq('is_public', true).neq('owner_id', me.id).gt('question_count', 0);
      if (term) q = q.or(`title.ilike.%${term.replace(/[%,()]/g, ' ')}%,subject.ilike.%${term.replace(/[%,()]/g, ' ')}%`);
      const { data, error } = await q.order('updated_at', { ascending: false }).limit(60);
      if (error) throw error;
      return data;
    },
  });

  async function copy(s: QuestionSet) {
    const { data, error } = await supabase.rpc('ce_copy_set', { p_set: s.id });
    if (error) return toast(friendlyError(error), 'error');
    toast('Copied to your library', 'success');
    if (onPick) onPick(data);
    else navigate(`/sets/${data.id}`);
  }

  return (
    <div>
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); setTerm(search.trim()); }}>
        <input className="field" placeholder="Search by title or subject…" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search public sets" />
        <button className="btn-primary">Search</button>
      </form>
      {lib.isLoading ? <PageLoader /> : lib.error ? <ErrorState error={friendlyError(lib.error)} /> : !lib.data!.length ? (
        <EmptyState>No public sets found.</EmptyState>
      ) : (
        <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {lib.data!.map((s) => (
            <SetCard key={s.id} set={s}>
              <button className="btn-primary btn-sm mt-3 w-full" onClick={() => copy(s)}>{onPick ? 'Copy & use' : 'Copy to my sets'}</button>
            </SetCard>
          ))}
        </div>
      )}
    </div>
  );
}

export function SetsPage() {
  const sets = useMySets();
  const [tab, setTab] = useState<'mine' | 'public'>('mine');
  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-4xl font-bold sm:text-5xl">Question Sets</h1>
        <Link to="/sets/new" className="btn-primary">+ New set</Link>
      </div>
      <div className="mt-6 flex gap-2" role="tablist">
        {(['mine', 'public'] as const).map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)} className={clsx('btn btn-sm border-2', tab === t ? 'border-cs-soft bg-cs/40' : 'border-white/20')}>
            {t === 'mine' ? 'My sets' : 'Public library'}
          </button>
        ))}
      </div>
      <div className="mt-6">
        {tab === 'public' ? (
          <PublicLibrary />
        ) : sets.isLoading ? (
          <PageLoader />
        ) : sets.error ? (
          <ErrorState error={friendlyError(sets.error)} />
        ) : !sets.data!.length ? (
          <EmptyState className="flex-col gap-4">
            <span>No sets yet. Write your own, or copy one from the public library.</span>
            <Link to="/sets/new" className="btn-primary">Build your first set</Link>
          </EmptyState>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {sets.data!.map((s) => <SetCard key={s.id} set={s} to={`/sets/${s.id}`} />)}
          </div>
        )}
      </div>
      <Footer />
    </div>
  );
}
