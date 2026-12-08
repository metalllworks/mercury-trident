-- ============================================================================
-- Cesium — stream, chat, reports, moderation
-- ============================================================================

-- ---------------------------------------------------------------------------
-- Stream (class feed)
-- ---------------------------------------------------------------------------
create table public.stream_posts (
  id              uuid primary key default gen_random_uuid(),
  class_id        uuid not null references public.classes(id) on delete cascade,
  author_id       uuid references public.profiles(id) on delete set null,
  kind            text not null default 'post' check (kind in ('post','assignment','live','system')),
  body            text not null check (char_length(trim(body)) between 1 and 2000),
  assignment_id   uuid references public.assignments(id) on delete cascade,
  live_session_id uuid references public.live_sessions(id) on delete cascade,
  pinned          boolean not null default false,
  created_at      timestamptz not null default now(),
  edited_at       timestamptz
);
create index stream_posts_class_idx on public.stream_posts (class_id, pinned desc, created_at desc);
alter table public.stream_posts enable row level security;

create table public.stream_replies (
  id         uuid primary key default gen_random_uuid(),
  post_id    uuid not null references public.stream_posts(id) on delete cascade,
  class_id   uuid not null references public.classes(id) on delete cascade,
  author_id  uuid not null references public.profiles(id) on delete cascade,
  body       text not null check (char_length(trim(body)) between 1 and 1000),
  created_at timestamptz not null default now()
);
create index stream_replies_post_idx on public.stream_replies (post_id, created_at);
alter table public.stream_replies enable row level security;

create table public.stream_likes (
  post_id    uuid not null references public.stream_posts(id) on delete cascade,
  user_id    uuid not null references public.profiles(id) on delete cascade,
  created_at timestamptz not null default now(),
  primary key (post_id, user_id)
);
alter table public.stream_likes enable row level security;

create policy "stream_posts: class reads" on public.stream_posts for select to authenticated
  using (public.can_access_class(class_id));
create policy "stream_posts: teacher or allowed student posts" on public.stream_posts for insert to authenticated
  with check (
    author_id = (select auth.uid()) and kind = 'post' and assignment_id is null and live_session_id is null
    and (public.is_class_teacher(class_id) or (
      public.is_class_student(class_id) and not public.is_muted(class_id)
      and exists (select 1 from public.classes c where c.id = class_id and c.students_can_post)
      and pinned = false)));
create policy "stream_posts: author or teacher edits" on public.stream_posts for update to authenticated
  using (author_id = (select auth.uid()) or public.is_class_teacher(class_id))
  with check (public.can_access_class(class_id));
create policy "stream_posts: author or teacher deletes" on public.stream_posts for delete to authenticated
  using (author_id = (select auth.uid()) or public.is_class_teacher(class_id));
revoke update on public.stream_posts from anon, authenticated;
grant update (body, pinned) on public.stream_posts to authenticated;

create policy "stream_replies: class reads" on public.stream_replies for select to authenticated
  using (public.can_access_class(class_id));
create policy "stream_replies: members reply" on public.stream_replies for insert to authenticated
  with check (author_id = (select auth.uid()) and public.can_access_class(class_id) and not public.is_muted(class_id));
create policy "stream_replies: author or teacher deletes" on public.stream_replies for delete to authenticated
  using (author_id = (select auth.uid()) or public.is_class_teacher(class_id));
revoke update on public.stream_replies from anon, authenticated;

create policy "stream_likes: class reads" on public.stream_likes for select to authenticated
  using (exists (select 1 from public.stream_posts p where p.id = post_id and public.can_access_class(p.class_id)));
create policy "stream_likes: like as self" on public.stream_likes for insert to authenticated
  with check (user_id = (select auth.uid())
              and exists (select 1 from public.stream_posts p where p.id = post_id and public.can_access_class(p.class_id)));
create policy "stream_likes: unlike own" on public.stream_likes for delete to authenticated
  using (user_id = (select auth.uid()));

create or replace function public.stream_before_write()
returns trigger language plpgsql security definer set search_path = '' as $$
declare v_extra text[];
begin
  select banned_words into v_extra from public.classes where id = new.class_id;
  new.body := trim(public.clean_text(new.body, v_extra));
  if tg_table_name = 'stream_posts' and tg_op = 'UPDATE' and new.body is distinct from old.body then
    new.edited_at := now();
  end if;
  -- Pinning is teacher-only
  if tg_table_name = 'stream_posts' and tg_op = 'UPDATE' and new.pinned is distinct from old.pinned
     and not public.is_class_teacher(new.class_id) and (select auth.uid()) is not null then
    raise exception 'Only the teacher can pin posts' using errcode = '42501';
  end if;
  -- Only authors may edit text
  if tg_table_name = 'stream_posts' and tg_op = 'UPDATE' and new.body is distinct from old.body
     and old.author_id is distinct from (select auth.uid()) and (select auth.uid()) is not null then
    raise exception 'Only the author can edit a post' using errcode = '42501';
  end if;
  return new;
end;
$$;
create trigger stream_posts_before_write before insert or update on public.stream_posts
  for each row execute function public.stream_before_write();

create or replace function public.stream_replies_before_insert()
returns trigger language plpgsql security definer set search_path = '' as $$
declare v_extra text[]; v_class uuid;
begin
  select class_id into v_class from public.stream_posts where id = new.post_id;
  if v_class is null then raise exception 'Post not found' using errcode = 'P0002'; end if;
  new.class_id := v_class;
  select banned_words into v_extra from public.classes where id = v_class;
  new.body := trim(public.clean_text(new.body, v_extra));
  if (select count(*) from public.stream_replies
       where author_id = new.author_id and created_at > now() - interval '30 seconds') >= 5 then
    raise exception 'Slow down! Try again in a few seconds.' using errcode = 'P0001';
  end if;
  return new;
end;
$$;
create trigger stream_replies_before_insert before insert on public.stream_replies
  for each row execute function public.stream_replies_before_insert();

-- ---------------------------------------------------------------------------
-- Chat (one room per class)
-- ---------------------------------------------------------------------------
create table public.chat_messages (
  id          uuid primary key default gen_random_uuid(),
  class_id    uuid not null references public.classes(id) on delete cascade,
  author_id   uuid not null references public.profiles(id) on delete cascade,
  body        text not null check (char_length(trim(body)) between 1 and 500),
  was_filtered boolean not null default false,
  deleted_at  timestamptz,
  deleted_by  uuid references public.profiles(id) on delete set null,
  created_at  timestamptz not null default now()
);
create index chat_messages_class_idx on public.chat_messages (class_id, created_at desc);
alter table public.chat_messages enable row level security;

create policy "chat: class reads" on public.chat_messages for select to authenticated
  using (public.can_access_class(class_id));
create policy "chat: members send" on public.chat_messages for insert to authenticated
  with check (
    author_id = (select auth.uid())
    and (public.is_class_teacher(class_id) or (
      public.is_class_student(class_id) and not public.is_muted(class_id)
      and exists (select 1 from public.classes c where c.id = class_id and c.chat_enabled))));
create policy "chat: teacher removes, author unsends" on public.chat_messages for update to authenticated
  using (public.is_class_teacher(class_id) or author_id = (select auth.uid()))
  with check (public.is_class_teacher(class_id) or author_id = (select auth.uid()));
revoke update, delete on public.chat_messages from anon, authenticated;
grant update (deleted_at) on public.chat_messages to authenticated;

create or replace function public.chat_before_write()
returns trigger language plpgsql security definer set search_path = '' as $$
declare v_extra text[]; v_clean text;
begin
  if tg_op = 'INSERT' then
    select banned_words into v_extra from public.classes where id = new.class_id;
    v_clean := trim(public.clean_text(new.body, v_extra));
    new.was_filtered := v_clean is distinct from trim(new.body);
    new.body := v_clean;
    new.deleted_at := null;
    new.deleted_by := null;
    new.created_at := now();
    if (select count(*) from public.chat_messages
         where author_id = new.author_id and class_id = new.class_id
           and created_at > now() - interval '10 seconds') >= 5 then
      raise exception 'You''re sending messages too fast. Wait a few seconds.' using errcode = 'P0001';
    end if;
  else
    if old.deleted_at is not null then
      raise exception 'Message already removed' using errcode = 'P0001';
    end if;
    if new.deleted_at is not null then
      new.deleted_at := now();
      new.deleted_by := (select auth.uid());
    end if;
  end if;
  return new;
end;
$$;
create trigger chat_before_write before insert or update on public.chat_messages
  for each row execute function public.chat_before_write();

-- Students only see the body of non-deleted messages; deleted bodies are blanked for everyone.
create or replace function public.chat_blank_deleted()
returns trigger language plpgsql as $$
begin
  if new.deleted_at is not null then
    new.body := '[removed]';
  end if;
  return new;
end;
$$;
create trigger chat_blank_deleted before update on public.chat_messages
  for each row when (new.deleted_at is not null) execute function public.chat_blank_deleted();

-- ---------------------------------------------------------------------------
-- Reports & moderation log
-- ---------------------------------------------------------------------------
create table public.reports (
  id          uuid primary key default gen_random_uuid(),
  class_id    uuid not null references public.classes(id) on delete cascade,
  reporter_id uuid not null references public.profiles(id) on delete cascade,
  target_kind text not null check (target_kind in ('chat','post','reply','user')),
  target_id   text not null,
  target_user uuid references public.profiles(id) on delete cascade,
  excerpt     text not null default '',
  reason      text not null check (char_length(trim(reason)) between 1 and 300),
  status      text not null default 'open' check (status in ('open','resolved','dismissed')),
  resolved_by uuid references public.profiles(id) on delete set null,
  created_at  timestamptz not null default now(),
  resolved_at timestamptz
);
create index reports_class_idx on public.reports (class_id, status, created_at desc);
alter table public.reports enable row level security;

create policy "reports: teacher reads class, reporter reads own" on public.reports for select to authenticated
  using (public.is_class_teacher(class_id) or reporter_id = (select auth.uid()));
create policy "reports: members file" on public.reports for insert to authenticated
  with check (reporter_id = (select auth.uid()) and public.can_access_class(class_id) and status = 'open');
create policy "reports: teacher resolves" on public.reports for update to authenticated
  using (public.is_class_teacher(class_id)) with check (public.is_class_teacher(class_id));
revoke update on public.reports from anon, authenticated;
grant update (status) on public.reports to authenticated;

create or replace function public.reports_before_write()
returns trigger language plpgsql security definer set search_path = '' as $$
begin
  if tg_op = 'INSERT' then
    new.reason := left(trim(new.reason), 300);
    -- Fill excerpt + target_user server-side so they can't be spoofed
    if new.target_kind = 'chat' then
      select left(body, 300), author_id into new.excerpt, new.target_user
        from public.chat_messages where id::text = new.target_id and class_id = new.class_id;
    elsif new.target_kind = 'post' then
      select left(body, 300), author_id into new.excerpt, new.target_user
        from public.stream_posts where id::text = new.target_id and class_id = new.class_id;
    elsif new.target_kind = 'reply' then
      select left(body, 300), author_id into new.excerpt, new.target_user
        from public.stream_replies where id::text = new.target_id and class_id = new.class_id;
    else
      select display_name, id into new.excerpt, new.target_user
        from public.profiles where id::text = new.target_id;
      if not public.shares_class(new.target_user) then
        new.target_user := null;
      end if;
    end if;
    if new.target_user is null then
      raise exception 'Nothing to report there' using errcode = 'P0002';
    end if;
    if (select count(*) from public.reports where reporter_id = new.reporter_id
         and created_at > now() - interval '1 hour') >= 20 then
      raise exception 'Too many reports. Try again later.' using errcode = 'P0001';
    end if;
  else
    if new.status is distinct from old.status and new.status <> 'open' then
      new.resolved_at := now();
      new.resolved_by := (select auth.uid());
    end if;
  end if;
  return new;
end;
$$;
create trigger reports_before_write before insert or update on public.reports
  for each row execute function public.reports_before_write();

create table public.moderation_log (
  id           bigint generated always as identity primary key,
  class_id     uuid not null references public.classes(id) on delete cascade,
  moderator_id uuid references public.profiles(id) on delete set null,
  target_user  uuid references public.profiles(id) on delete set null,
  action       text not null,
  details      text not null default '',
  created_at   timestamptz not null default now()
);
create index moderation_log_class_idx on public.moderation_log (class_id, created_at desc);
alter table public.moderation_log enable row level security;
create policy "moderation_log: teacher reads" on public.moderation_log for select to authenticated
  using (public.is_class_teacher(class_id));
revoke insert, update, delete on public.moderation_log from anon, authenticated;

-- Mute (minutes > 0) or unmute (minutes = 0) a student in a class.
create or replace function public.set_mute(p_class uuid, p_user uuid, p_minutes integer)
returns timestamptz
language plpgsql
security definer
set search_path = ''
as $$
declare v_until timestamptz;
begin
  if not public.is_class_teacher(p_class) then raise exception 'Not your class' using errcode = '42501'; end if;
  if p_minutes < 0 or p_minutes > 525600 then raise exception 'Invalid duration' using errcode = 'P0001'; end if;
  v_until := case when p_minutes = 0 then null else now() + make_interval(mins => p_minutes) end;
  update public.class_members set muted_until = v_until where class_id = p_class and user_id = p_user;
  if not found then raise exception 'Student not in class' using errcode = 'P0002'; end if;
  insert into public.moderation_log (class_id, moderator_id, target_user, action, details)
  values (p_class, (select auth.uid()), p_user, case when p_minutes = 0 then 'unmute' else 'mute' end,
          case when p_minutes = 0 then '' else p_minutes || ' minutes' end);
  return v_until;
end;
$$;

create or replace function public.remove_student(p_class uuid, p_user uuid)
returns void
language plpgsql
security definer
set search_path = ''
as $$
begin
  if not public.is_class_teacher(p_class) then raise exception 'Not your class' using errcode = '42501'; end if;
  delete from public.class_members where class_id = p_class and user_id = p_user;
  if not found then raise exception 'Student not in class' using errcode = 'P0002'; end if;
  insert into public.moderation_log (class_id, moderator_id, target_user, action)
  values (p_class, (select auth.uid()), p_user, 'remove');
end;
$$;

-- Log chat removals made by teachers.
create or replace function public.chat_after_delete_log()
returns trigger language plpgsql security definer set search_path = '' as $$
begin
  if new.deleted_at is not null and old.deleted_at is null and new.deleted_by is distinct from old.author_id then
    insert into public.moderation_log (class_id, moderator_id, target_user, action, details)
    values (new.class_id, new.deleted_by, old.author_id, 'delete_message', left(old.body, 200));
  end if;
  return null;
end;
$$;
create trigger chat_after_delete_log after update on public.chat_messages
  for each row execute function public.chat_after_delete_log();
