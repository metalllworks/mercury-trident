import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import { useInfiniteQuery, useQueryClient, type InfiniteData } from '@tanstack/react-query';
import clsx from 'clsx';
import { supabase } from '@/lib/supabase';
import { useMe } from '@/auth/AuthProvider';
import { useMyClasses, useRoster } from '@/lib/queries';
import { useProfiles, UNKNOWN_LOOK } from '@/lib/useProfiles';
import { friendlyError } from '@/lib/errors';
import { dateTime, timeAgo } from '@/lib/format';
import { toast } from '@/components/toast';
import { PageLoader } from '@/components/Spinner';
import { EmptyState } from '@/components/EmptyState';
import { Avatar } from '@/features/avatar/Avatar';
import { ReportDialog } from '@/features/moderation/ReportDialog';
import type { ChatMessage, ClassWithTeacher } from '@/lib/types';

const PAGE = 50;

export function ChatPage() {
  const { classId } = useParams();
  const classes = useMyClasses();
  const navigate = useNavigate();
  const current = classes.data?.find((c) => c.id === classId) ?? null;

  useEffect(() => {
    if (!classId && classes.data?.length && window.matchMedia('(min-width: 1024px)').matches) {
      navigate(`/chat/${classes.data[0]!.id}`, { replace: true });
    }
  }, [classId, classes.data, navigate]);

  if (classes.isLoading) return <PageLoader />;
  if (!classes.data?.length) return <EmptyState>Join a class to chat with your classmates.</EmptyState>;

  return (
    <div className="flex h-[calc(var(--app-h)-9rem)] min-h-[480px] gap-4 lg:h-[calc(var(--app-h)-4rem)]">
      <aside className={clsx('w-full shrink-0 flex-col gap-2 overflow-y-auto lg:flex lg:w-72', current ? 'hidden' : 'flex')}>
        <h1 className="mb-2 text-4xl font-bold">Chat</h1>
        {classes.data.map((c) => (
          <Link key={c.id} to={`/chat/${c.id}`} className={clsx('flex items-center gap-3 rounded-xl border-2 px-3 py-3 transition', c.id === classId ? 'border-white bg-white/10' : 'border-white/10 hover:border-white/40')}>
            <span className="h-10 w-10 shrink-0 rounded-xl" style={{ background: c.display_color }} aria-hidden />
            <span className="min-w-0">
              <span className="block truncate font-bold">{c.name}</span>
              <span className="block truncate text-xs text-white/60">{c.teacher_name}, Period {c.period}{!c.chat_enabled && ', chat paused'}</span>
            </span>
          </Link>
        ))}
      </aside>
      {current ? <Room cls={current} key={current.id} /> : <div className="hidden flex-1 items-center justify-center text-white/50 lg:flex">Pick a class</div>}
    </div>
  );
}

function Room({ cls }: { cls: ClassWithTeacher }) {
  const me = useMe();
  const qc = useQueryClient();
  const isTeacher = cls.teacher_id === me.id;
  const roster = useRoster(cls.id);
  const scroller = useRef<HTMLDivElement>(null);
  const [body, setBody] = useState('');
  const [sending, setSending] = useState(false);
  const [reporting, setReporting] = useState<string | null>(null);
  const key = useMemo(() => ['chat', cls.id], [cls.id]);

  const msgs = useInfiniteQuery({
    queryKey: key,
    initialPageParam: null as string | null,
    queryFn: async ({ pageParam }) => {
      let q = supabase.from('ce_chat_messages').select('*').eq('class_id', cls.id).order('created_at', { ascending: false }).limit(PAGE);
      if (pageParam) q = q.lt('created_at', pageParam);
      const { data, error } = await q;
      if (error) throw error;
      return data;
    },
    getNextPageParam: (last) => (last.length === PAGE ? last[last.length - 1]!.created_at : null),
  });
  const list = useMemo(() => [...(msgs.data?.pages.flat() ?? [])].reverse(), [msgs.data]);
  const people = useProfiles([cls.teacher_id, ...list.map((m) => m.author_id)]);

  // Realtime: new messages and removals
  useEffect(() => {
    const ch = supabase
      .channel(`chat-${cls.id}-${Math.random().toString(36).slice(2, 7)}`)
      .on('postgres_changes', { event: '*', schema: 'public', table: 'ce_chat_messages', filter: `class_id=eq.${cls.id}` }, (payload) => {
        const row = payload.new as ChatMessage;
        qc.setQueryData<InfiniteData<ChatMessage[]>>(key, (old) => {
          if (!old) return old;
          const pages = old.pages.map((p) => p.map((m) => (m.id === row.id ? row : m)));
          const exists = pages.some((p) => p.some((m) => m.id === row.id));
          if (!exists && payload.eventType === 'INSERT') pages[0] = [row, ...(pages[0] ?? [])];
          return { ...old, pages };
        });
      })
      .subscribe();
    return () => {
      void supabase.removeChannel(ch);
    };
  }, [cls.id, key, qc]);

  // Stick to the bottom when new messages arrive (if already near the bottom)
  const lastId = list[list.length - 1]?.id;
  useEffect(() => {
    const el = scroller.current;
    if (!el) return;
    if (el.scrollHeight - el.scrollTop - el.clientHeight < 200 || list[list.length - 1]?.author_id === me.id) el.scrollTop = el.scrollHeight;
  }, [lastId]); // eslint-disable-line react-hooks/exhaustive-deps

  const myRow = roster.data?.find((r) => r.id === me.id);
  const muted = !!myRow?.muted_until && new Date(myRow.muted_until).getTime() > Date.now();
  const disabled = !isTeacher && (!cls.chat_enabled || muted);

  async function send(e: FormEvent) {
    e.preventDefault();
    if (!body.trim() || sending) return;
    setSending(true);
    const { data, error } = await supabase.from('ce_chat_messages').insert({ class_id: cls.id, author_id: me.id, body: body.trim() }).select().single();
    setSending(false);
    if (error) return toast(friendlyError(error), 'error');
    setBody('');
    if (data.was_filtered) toast('Some words were filtered.', 'info');
    qc.setQueryData<InfiniteData<ChatMessage[]>>(key, (old) => {
      if (!old || old.pages.some((p) => p.some((m) => m.id === data.id))) return old;
      const pages = [...old.pages];
      pages[0] = [data, ...(pages[0] ?? [])];
      return { ...old, pages };
    });
  }

  async function remove(m: ChatMessage) {
    const { error } = await supabase.from('ce_chat_messages').update({ deleted_at: new Date().toISOString() }).eq('id', m.id);
    if (error) toast(friendlyError(error), 'error');
  }

  async function mute(userId: string, minutes: number) {
    const { error } = await supabase.rpc('ce_set_mute', { p_class: cls.id, p_user: userId, p_minutes: minutes });
    if (error) return toast(friendlyError(error), 'error');
    toast('Student muted', 'success');
    void qc.invalidateQueries({ queryKey: ['roster', cls.id] });
  }

  return (
    <section className="flex min-w-0 flex-1 flex-col overflow-hidden rounded-xl border border-white/15 bg-black/60" aria-label={`${cls.name} chat`}>
      <header className="flex items-center gap-3 border-b-2 border-white/10 px-4 py-3" style={{ boxShadow: `inset 4px 0 0 ${cls.display_color}` }}>
        <Link to="/chat" className="text-2xl lg:hidden" aria-label="Back to chats">←</Link>
        <div className="min-w-0 flex-1">
          <h2 className="truncate text-xl font-bold">{cls.name}</h2>
          <p className="text-xs text-white/70">{roster.data?.length ?? 0} students, {cls.teacher_name} can see everything here</p>
        </div>
        {isTeacher && <Link to="/moderation" className="btn-ghost btn-sm">Moderation</Link>}
      </header>
      <div ref={scroller} className="flex-1 overflow-y-auto px-3 py-3 scrollbar-thin sm:px-5" role="log" aria-live="polite">
        {msgs.hasNextPage && (
          <div className="mb-3 text-center">
            <button className="btn-ghost btn-sm" onClick={() => msgs.fetchNextPage()} disabled={msgs.isFetchingNextPage}>Load older</button>
          </div>
        )}
        {msgs.isLoading ? <PageLoader /> : list.length === 0 ? <EmptyState>No messages yet. Say hi!</EmptyState> : null}
        {list.map((m, i) => {
          const who = people.data?.get(m.author_id);
          const mine = m.author_id === me.id;
          const prev = list[i - 1];
          const grouped = prev && prev.author_id === m.author_id && new Date(m.created_at).getTime() - new Date(prev.created_at).getTime() < 5 * 60_000;
          const fromTeacher = m.author_id === cls.teacher_id;
          return (
            <div key={m.id} className={clsx('group flex gap-3', grouped ? 'mt-0.5' : 'mt-3')}>
              <div className="w-9 shrink-0">{!grouped && <Avatar look={who?.look ?? UNKNOWN_LOOK} size={36} />}</div>
              <div className="min-w-0 flex-1">
                {!grouped && (
                  <p className="text-sm">
                    <b className={clsx(fromTeacher && 'text-gold', mine && 'text-cs-soft')}>{who?.display_name ?? '…'}</b>
                    {fromTeacher && <span className="ml-1 rounded bg-gold/20 px-1 text-[10px] font-bold text-gold">TEACHER</span>}
                    <span className="ml-2 text-xs text-white/40" title={dateTime(m.created_at)}>{timeAgo(m.created_at)}</span>
                  </p>
                )}
                <div className="flex items-start gap-2">
                  <p className={clsx('whitespace-pre-wrap break-words', m.deleted_at && 'italic text-white/40')}>
                    {m.body}
                    {isTeacher && m.was_filtered && !m.deleted_at && <span className="ml-2 text-[10px] font-bold text-amber-300">FILTERED</span>}
                  </p>
                  {!m.deleted_at && (
                    <span className="ml-auto flex shrink-0 gap-2 text-xs text-white/40 opacity-0 transition group-hover:opacity-100 group-focus-within:opacity-100">
                      {(isTeacher || mine) && <button className="hover:text-red-300" onClick={() => remove(m)}>{mine && !isTeacher ? 'Unsend' : 'Delete'}</button>}
                      {isTeacher && !fromTeacher && <button className="hover:text-amber-300" onClick={() => mute(m.author_id, 60)}>Mute 1h</button>}
                      {!isTeacher && !mine && <button className="hover:text-white" onClick={() => setReporting(m.id)}>Report</button>}
                    </span>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>
      <form onSubmit={send} className="flex gap-2 border-t-2 border-white/10 p-3">
        <input
          className="field flex-1"
          value={body}
          onChange={(e) => setBody(e.target.value)}
          maxLength={500}
          disabled={disabled}
          placeholder={disabled ? (muted ? `You’re muted until ${dateTime(myRow?.muted_until)}` : 'Your teacher paused chat') : `Message ${cls.name}…`}
          aria-label="Message"
        />
        <button className="btn-primary" disabled={disabled || sending || !body.trim()}>Send</button>
      </form>
      {reporting && <ReportDialog classId={cls.id} kind="chat" targetId={reporting} onClose={() => setReporting(null)} />}
    </section>
  );
}
