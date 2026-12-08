import { useMemo, useState, type FormEvent } from 'react';
import { Link } from 'react-router';
import { useInfiniteQuery, useQuery, useQueryClient } from '@tanstack/react-query';
import clsx from 'clsx';
import { supabase } from '@/lib/supabase';
import { useMe } from '@/auth/AuthProvider';
import { useProfiles, UNKNOWN_LOOK } from '@/lib/useProfiles';
import { useRealtimeInvalidate } from '@/lib/queries';
import { Avatar } from '@/features/avatar/Avatar';
import { timeAgo } from '@/lib/format';
import { friendlyError } from '@/lib/errors';
import { toast } from '@/components/toast';
import { Spinner } from '@/components/Spinner';
import { EmptyState } from '@/components/EmptyState';
import { ConfirmDialog } from '@/components/Modal';
import { ReportDialog } from '@/features/moderation/ReportDialog';
import type { ClassWithTeacher, StreamPost, StreamReply } from '@/lib/types';
import { Pin } from 'lucide-react';
import { Ico } from '@/components/icons';

const PAGE = 20;

export function Stream({ cls }: { cls: ClassWithTeacher }) {
  const me = useMe();
  const qc = useQueryClient();
  const isTeacher = cls.teacher_id === me.id;
  const canPost = isTeacher || cls.students_can_post;

  const posts = useInfiniteQuery({
    queryKey: ['stream', cls.id],
    initialPageParam: 0,
    queryFn: async ({ pageParam }) => {
      const { data, error } = await supabase
        .from('ce_stream_posts')
        .select('*')
        .eq('class_id', cls.id)
        .order('pinned', { ascending: false })
        .order('created_at', { ascending: false })
        .range(pageParam, pageParam + PAGE - 1);
      if (error) throw error;
      return data;
    },
    getNextPageParam: (last, all) => (last.length === PAGE ? all.length * PAGE : undefined),
  });
  const list = useMemo(() => posts.data?.pages.flat() ?? [], [posts.data]);
  const postIds = list.map((p) => p.id);

  const extras = useQuery({
    queryKey: ['stream-extras', cls.id, postIds.join(',')],
    enabled: postIds.length > 0,
    queryFn: async () => {
      const [r, l] = await Promise.all([
        supabase.from('ce_stream_replies').select('*').in('post_id', postIds).order('created_at'),
        supabase.from('ce_stream_likes').select('post_id, user_id').in('post_id', postIds),
      ]);
      if (r.error) throw r.error;
      if (l.error) throw l.error;
      return { replies: r.data, likes: l.data };
    },
  });

  const authorIds = useMemo(() => {
    const s = new Set<string>([cls.teacher_id]);
    list.forEach((p) => p.author_id && s.add(p.author_id));
    extras.data?.replies.forEach((r) => s.add(r.author_id));
    return [...s];
  }, [list, extras.data, cls.teacher_id]);
  const people = useProfiles(authorIds);

  useRealtimeInvalidate('stream-posts', 'ce_stream_posts', `class_id=eq.${cls.id}`, [['stream', cls.id]]);
  useRealtimeInvalidate('stream-replies', 'ce_stream_replies', `class_id=eq.${cls.id}`, [['stream-extras', cls.id]]);
  useRealtimeInvalidate('stream-likes', 'ce_stream_likes', undefined, [['stream-extras', cls.id]]);

  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ['stream', cls.id] });
    void qc.invalidateQueries({ queryKey: ['stream-extras', cls.id] });
  };

  return (
    <section aria-labelledby="stream-h" className="min-w-0 lg:flex lg:h-full lg:min-h-0 lg:flex-col">
      <h2 id="stream-h" className="text-[34px] font-bold sm:text-[38px]">Stream</h2>
      {canPost && <Composer classId={cls.id} onPosted={refresh} />}
      <div className="mt-4 max-h-[calc(var(--app-h)*0.75)] overflow-y-auto pr-2 scrollbar-thin lg:max-h-none lg:min-h-0 lg:flex-1" role="feed" aria-busy={posts.isFetching}>
        {posts.isLoading ? (
          <div className="py-10"><Spinner /></div>
        ) : list.length === 0 ? (
          <EmptyState>No posts yet.</EmptyState>
        ) : (
          list.map((p) => (
            <PostItem
              key={p.id}
              post={p}
              replies={extras.data?.replies.filter((r) => r.post_id === p.id) ?? []}
              likes={extras.data?.likes.filter((l) => l.post_id === p.id) ?? []}
              people={people.data}
              isTeacher={isTeacher}
              meId={me.id}
              classId={cls.id}
              onChange={refresh}
            />
          ))
        )}
        {posts.hasNextPage && (
          <button className="btn-ghost btn-sm my-4" onClick={() => posts.fetchNextPage()} disabled={posts.isFetchingNextPage}>
            {posts.isFetchingNextPage ? 'Loading…' : 'Load older posts'}
          </button>
        )}
      </div>
    </section>
  );
}

function Composer({ classId, onPosted }: { classId: string; onPosted: () => void }) {
  const me = useMe();
  const [body, setBody] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!body.trim()) return;
    setBusy(true);
    const { error } = await supabase.from('ce_stream_posts').insert({ class_id: classId, author_id: me.id, body: body.trim() });
    setBusy(false);
    if (error) return toast(friendlyError(error), 'error');
    setBody('');
    onPosted();
  }
  return (
    <form onSubmit={submit} className="mt-4 flex flex-col gap-2 sm:flex-row">
      <textarea
        className="field min-h-[52px] flex-1 resize-y"
        placeholder={me.role === 'teacher' ? 'Announce something to your class…' : 'Share something with your class…'}
        value={body}
        maxLength={2000}
        rows={2}
        onChange={(e) => setBody(e.target.value)}
        aria-label="New post"
      />
      <button className="btn-primary self-end sm:self-stretch" disabled={busy || !body.trim()}>{busy ? 'Posting…' : 'Post'}</button>
    </form>
  );
}

function PostItem({
  post, replies, likes, people, isTeacher, meId, classId, onChange,
}: {
  post: StreamPost; replies: StreamReply[]; likes: { post_id: string; user_id: string }[];
  people: Map<string, import('@/lib/useProfiles').MiniProfile> | undefined;
  isTeacher: boolean; meId: string; classId: string; onChange: () => void;
}) {
  const author = post.author_id ? people?.get(post.author_id) : undefined;
  const liked = likes.some((l) => l.user_id === meId);
  const [replying, setReplying] = useState(false);
  const [reply, setReply] = useState('');
  const [busy, setBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [reporting, setReporting] = useState<{ kind: 'post' | 'reply'; id: string } | null>(null);

  async function toggleLike() {
    const q = liked
      ? supabase.from('ce_stream_likes').delete().eq('post_id', post.id).eq('user_id', meId)
      : supabase.from('ce_stream_likes').insert({ post_id: post.id, user_id: meId });
    const { error } = await q;
    if (error) toast(friendlyError(error), 'error');
    onChange();
  }

  async function sendReply(e: FormEvent) {
    e.preventDefault();
    if (!reply.trim()) return;
    setBusy(true);
    const { error } = await supabase.from('ce_stream_replies').insert({ post_id: post.id, class_id: classId, author_id: meId, body: reply.trim() });
    setBusy(false);
    if (error) return toast(friendlyError(error), 'error');
    setReply('');
    setReplying(false);
    onChange();
  }

  async function togglePin() {
    const { error } = await supabase.from('ce_stream_posts').update({ pinned: !post.pinned }).eq('id', post.id);
    if (error) toast(friendlyError(error), 'error');
    onChange();
  }

  async function remove() {
    const { error } = await supabase.from('ce_stream_posts').delete().eq('id', post.id);
    setConfirmDelete(false);
    if (error) return toast(friendlyError(error), 'error');
    onChange();
  }

  const link = post.assignment_id ? `/assignments/${post.assignment_id}` : post.live_session_id ? (isTeacher ? `/host/${post.live_session_id}` : `/play/live/${post.live_session_id}`) : null;

  return (
    <article className="border-b border-white/10 py-5">
      <div className="flex items-start gap-4 sm:gap-7">
        <span className="hidden shrink-0 sm:inline-block"><Avatar look={author?.look ?? UNKNOWN_LOOK} size={88} ring /></span>
        <span className="inline-block shrink-0 sm:hidden"><Avatar look={author?.look ?? UNKNOWN_LOOK} size={52} ring /></span>
        <div className="min-w-0 flex-1 pt-1 sm:pt-5">
          {post.pinned && <p className="mb-1 text-xs font-bold text-cs-soft"><Ico icon={Pin} size={12} className="mr-1" />Pinned</p>}
          {post.kind === 'post' && <p className="text-sm text-white/60">{author?.display_name ?? 'Someone'}, {timeAgo(post.created_at)}{post.edited_at ? ', edited' : ''}</p>}
          <p className="whitespace-pre-wrap break-words text-xl sm:text-[28px] sm:leading-snug">
            {link ? <Link to={link} className="hover:text-cs-soft">{post.body}</Link> : post.body}
          </p>
          {post.kind !== 'post' && <p className="text-sm text-white/50">{timeAgo(post.created_at)}</p>}
        </div>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-x-6 gap-y-2 pl-1 sm:pl-2">
        <button onClick={toggleLike} className={clsx('text-lg font-bold underline underline-offset-4 sm:text-2xl', liked && 'text-cs-soft')} aria-pressed={liked}>
          {liked ? 'Liked' : 'Like Post'}{likes.length > 0 && ` (${likes.length})`}
        </button>
        <button onClick={() => setReplying((v) => !v)} className="text-lg font-bold underline underline-offset-4 sm:text-2xl">Reply</button>
        {isTeacher && <button onClick={togglePin} className="text-sm underline text-white/60 hover:text-white">{post.pinned ? 'Unpin' : 'Pin'}</button>}
        {(isTeacher || post.author_id === meId) && (
          <button onClick={() => setConfirmDelete(true)} className="text-sm underline text-white/60 hover:text-red-300">Delete</button>
        )}
        {!isTeacher && post.author_id && post.author_id !== meId && (
          <button onClick={() => setReporting({ kind: 'post', id: post.id })} className="text-sm underline text-white/50 hover:text-white">Report</button>
        )}
      </div>
      {(replies.length > 0 || replying) && (
        <div className="ml-6 mt-3 space-y-3 border-l-2 border-white/15 pl-4 sm:ml-24">
          {replies.map((r) => {
            const who = people?.get(r.author_id);
            return (
              <div key={r.id} className="flex items-start gap-3">
                <Avatar look={who?.look ?? UNKNOWN_LOOK} size={36} />
                <div className="min-w-0 flex-1">
                  <p className="text-sm text-white/60">
                    <span className="font-bold text-white/90">{who?.display_name ?? 'Someone'}</span>, {timeAgo(r.created_at)}
                  </p>
                  <p className="whitespace-pre-wrap break-words">{r.body}</p>
                  <div className="flex gap-4 text-xs text-white/50">
                    {(isTeacher || r.author_id === meId) && (
                      <button className="underline hover:text-red-300" onClick={async () => {
                        const { error } = await supabase.from('ce_stream_replies').delete().eq('id', r.id);
                        if (error) toast(friendlyError(error), 'error');
                        onChange();
                      }}>Delete</button>
                    )}
                    {!isTeacher && r.author_id !== meId && (
                      <button className="underline hover:text-white" onClick={() => setReporting({ kind: 'reply', id: r.id })}>Report</button>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
          {replying && (
            <form onSubmit={sendReply} className="flex gap-2">
              <input className="field flex-1" value={reply} onChange={(e) => setReply(e.target.value)} maxLength={1000} placeholder="Write a reply…" aria-label="Reply" autoFocus />
              <button className="btn-primary btn-sm" disabled={busy || !reply.trim()}>Send</button>
            </form>
          )}
        </div>
      )}
      <ConfirmDialog open={confirmDelete} title="Delete this post?" body="Replies and likes will be deleted too." confirmLabel="Delete" danger onConfirm={remove} onClose={() => setConfirmDelete(false)} />
      {reporting && <ReportDialog classId={classId} kind={reporting.kind} targetId={reporting.id} onClose={() => setReporting(null)} />}
    </article>
  );
}
