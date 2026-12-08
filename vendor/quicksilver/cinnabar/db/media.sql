-- EyeCandy (video), EarCandy (music) and Metallitor (code projects). Safe to run again. Run after schema, signup,
-- suite and ratelimit.
-- Uploads go to the public "media" bucket, in a folder named after the uploader. The free Supabase plan allows 1 GB of
-- storage in total and 50 MB per file, so each account may keep at most 250 MB and 60 files there.

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('media', 'media', true, 52428800, array['video/mp4', 'video/webm', 'video/ogg', 'video/quicktime', 'audio/mpeg', 'audio/mp4', 'audio/x-m4a', 'audio/aac', 'audio/ogg', 'audio/webm', 'audio/flac', 'audio/wav', 'audio/x-wav', 'image/png', 'image/jpeg', 'image/webp'])
on conflict (id) do update set public = true, file_size_limit = excluded.file_size_limit, allowed_mime_types = excluded.allowed_mime_types;

create or replace function public.mc_room() returns boolean language sql stable security definer set search_path = public, storage as $$
  select count(*) < 60 and coalesce(sum((o.metadata->>'size')::bigint), 0) < 250 * 1024 * 1024
  from storage.objects o where o.bucket_id = 'media' and (storage.foldername(o.name))[1] = auth.uid()::text $$;
revoke all on function public.mc_room() from public, anon;
grant execute on function public.mc_room() to authenticated;
drop policy if exists "media uploads into own folder" on storage.objects;
create policy "media uploads into own folder" on storage.objects for insert to authenticated
  with check (bucket_id = 'media' and (storage.foldername(name))[1] = auth.uid()::text and public.mc_room());
drop policy if exists "media owners delete" on storage.objects;
create policy "media owners delete" on storage.objects for delete to authenticated
  using (bucket_id = 'media' and (storage.foldername(name))[1] = auth.uid()::text);

create table if not exists public.mc_media (
  id uuid primary key default gen_random_uuid(),
  owner uuid not null default auth.uid() references auth.users(id) on delete cascade,
  kind text not null check (kind in ('video', 'track')),
  title text not null check (char_length(title) between 1 and 120),
  body text not null default '' check (char_length(body) <= 5000),
  file text not null,
  cover text,
  duration real,
  artist text not null default '' check (char_length(artist) <= 80),
  album text not null default '' check (char_length(album) <= 80),
  genre text not null default '' check (char_length(genre) <= 40),
  visibility text not null default 'public' check (visibility in ('public', 'unlisted', 'private')),
  views bigint not null default 0,
  hidden boolean not null default false,
  created_at timestamptz not null default now(),
  check (file like owner::text || '/%' and (cover is null or cover like owner::text || '/%'))
);
create index if not exists mc_media_feed on public.mc_media(kind, created_at desc) where visibility = 'public' and not hidden;
create index if not exists mc_media_owner on public.mc_media(owner, created_at desc);
create table if not exists public.mc_votes (
  media_id uuid not null references public.mc_media(id) on delete cascade,
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  v smallint not null check (v in (1, -1)),
  primary key (media_id, user_id)
);
create table if not exists public.mc_comments (
  id uuid primary key default gen_random_uuid(),
  media_id uuid not null references public.mc_media(id) on delete cascade,
  author uuid not null default auth.uid() references auth.users(id) on delete cascade,
  body text not null check (char_length(body) between 1 and 2000),
  created_at timestamptz not null default now()
);
create index if not exists mc_comments_media on public.mc_comments(media_id, created_at desc);
create table if not exists public.mc_subs (
  channel uuid not null references auth.users(id) on delete cascade,
  subscriber uuid not null default auth.uid() references auth.users(id) on delete cascade,
  at timestamptz not null default now(),
  primary key (channel, subscriber),
  check (channel <> subscriber)
);
create table if not exists public.mc_playlists (
  id uuid primary key default gen_random_uuid(),
  owner uuid not null default auth.uid() references auth.users(id) on delete cascade,
  kind text not null check (kind in ('video', 'track')),
  name text not null check (char_length(name) between 1 and 80),
  items uuid[] not null default '{}' check (cardinality(items) <= 500),
  public boolean not null default false,
  updated_at timestamptz not null default now()
);
create table if not exists public.mc_seen (
  media_id uuid not null references public.mc_media(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  at timestamptz not null default now(),
  primary key (media_id, user_id)
);
create table if not exists public.mc_reports (
  id bigint generated always as identity primary key,
  media_id uuid not null references public.mc_media(id) on delete cascade,
  reporter uuid not null default auth.uid() references auth.users(id) on delete cascade,
  reason text not null default '' check (char_length(reason) <= 500),
  at timestamptz not null default now(),
  unique (media_id, reporter)
);

create or replace function public.mc_visible(m uuid) returns boolean language sql stable security definer set search_path = public as $$
  select exists (select 1 from mc_media where id = m and (owner = auth.uid() or (visibility <> 'private' and not hidden))) $$;

alter table public.mc_media enable row level security;
alter table public.mc_votes enable row level security;
alter table public.mc_comments enable row level security;
alter table public.mc_subs enable row level security;
alter table public.mc_playlists enable row level security;
alter table public.mc_seen enable row level security;
alter table public.mc_reports enable row level security;
drop policy if exists "see media" on public.mc_media;
drop policy if exists "add media" on public.mc_media;
drop policy if exists "edit own media" on public.mc_media;
drop policy if exists "delete own media" on public.mc_media;
create policy "see media" on public.mc_media for select to authenticated using (owner = auth.uid() or (visibility <> 'private' and not hidden));
create policy "add media" on public.mc_media for insert to authenticated with check (owner = auth.uid() and not hidden and views = 0);
create policy "edit own media" on public.mc_media for update to authenticated using (owner = auth.uid()) with check (owner = auth.uid());
create policy "delete own media" on public.mc_media for delete to authenticated using (owner = auth.uid());
drop policy if exists "own votes" on public.mc_votes;
create policy "own votes" on public.mc_votes for all to authenticated using (user_id = auth.uid()) with check (user_id = auth.uid() and mc_visible(media_id));
drop policy if exists "see comments" on public.mc_comments;
drop policy if exists "write comments" on public.mc_comments;
drop policy if exists "delete comments" on public.mc_comments;
create policy "see comments" on public.mc_comments for select to authenticated using (mc_visible(media_id));
create policy "write comments" on public.mc_comments for insert to authenticated with check (author = auth.uid() and mc_visible(media_id));
create policy "delete comments" on public.mc_comments for delete to authenticated
  using (author = auth.uid() or exists (select 1 from mc_media m where m.id = media_id and m.owner = auth.uid()));
drop policy if exists "own subs" on public.mc_subs;
create policy "own subs" on public.mc_subs for all to authenticated using (subscriber = auth.uid()) with check (subscriber = auth.uid());
drop policy if exists "see playlists" on public.mc_playlists;
drop policy if exists "own playlists" on public.mc_playlists;
create policy "see playlists" on public.mc_playlists for select to authenticated using (owner = auth.uid() or public);
create policy "own playlists" on public.mc_playlists for all to authenticated using (owner = auth.uid()) with check (owner = auth.uid());
drop policy if exists "report media" on public.mc_reports;
create policy "report media" on public.mc_reports for insert to authenticated with check (reporter = auth.uid() and mc_visible(media_id));
revoke all on public.mc_media, public.mc_votes, public.mc_comments, public.mc_subs, public.mc_playlists, public.mc_seen, public.mc_reports from anon, authenticated;
grant select, insert, delete on public.mc_media to authenticated;
grant update (title, body, cover, duration, artist, album, genre, visibility) on public.mc_media to authenticated;   -- never views or hidden
grant select, insert, update, delete on public.mc_votes, public.mc_subs, public.mc_playlists to authenticated;
grant select, insert, delete on public.mc_comments to authenticated;
grant insert on public.mc_reports to authenticated;

-- Likes, dislikes, comment counts and the caller's own vote for a set of items.
create or replace function public.mc_stats(p_ids uuid[]) returns table (id uuid, likes bigint, dislikes bigint, comments bigint, mine smallint)
language sql stable security definer set search_path = public as $$
  select m.id,
    (select count(*) from mc_votes v where v.media_id = m.id and v.v = 1),
    (select count(*) from mc_votes v where v.media_id = m.id and v.v = -1),
    (select count(*) from mc_comments c where c.media_id = m.id),
    (select v.v from mc_votes v where v.media_id = m.id and v.user_id = auth.uid())
  from mc_media m where m.id = any(p_ids[1:200]) and (m.owner = auth.uid() or (m.visibility <> 'private' and not m.hidden)) $$;
-- Subscriber count of a channel, and whether the caller subscribes.
create or replace function public.mc_channel(p uuid) returns jsonb language sql stable security definer set search_path = public as $$
  select jsonb_build_object('subs', (select count(*) from mc_subs where channel = p), 'mine', exists (select 1 from mc_subs where channel = p and subscriber = auth.uid())) $$;
-- One view per person per six hours.
create or replace function public.mc_view(p uuid) returns void language plpgsql security definer set search_path = public as $$
begin
  if auth.uid() is null or not mc_visible(p) then return; end if;
  if exists (select 1 from mc_seen where media_id = p and user_id = auth.uid() and at > now() - interval '6 hours') then return; end if;
  insert into mc_seen (media_id, user_id) values (p, auth.uid()) on conflict (media_id, user_id) do update set at = now();
  update mc_media set views = views + 1 where id = p;
end $$;
revoke all on function public.mc_stats(uuid[]), public.mc_channel(uuid), public.mc_view(uuid), public.mc_visible(uuid) from public, anon;
grant execute on function public.mc_stats(uuid[]), public.mc_channel(uuid), public.mc_view(uuid), public.mc_visible(uuid) to authenticated;

-- ── Metallitor: code projects (a folder of text files), shared by username ──
create table if not exists public.ide_projects (
  id uuid primary key default gen_random_uuid(),
  owner uuid not null default auth.uid() references auth.users(id) on delete cascade,
  name text not null check (char_length(name) between 1 and 80),
  files jsonb not null default '{}' check (jsonb_typeof(files) = 'object' and pg_column_size(files) < 2000000),
  updated_at timestamptz not null default now(),
  updated_by uuid default auth.uid()
);
create index if not exists ide_projects_owner on public.ide_projects(owner, updated_at desc);
create table if not exists public.ide_collab (
  project_id uuid not null references public.ide_projects(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  primary key (project_id, user_id)
);
create or replace function public.ide_can(p uuid) returns boolean language sql stable security definer set search_path = public as $$
  select exists (select 1 from ide_projects where id = p and owner = auth.uid()) or exists (select 1 from ide_collab where project_id = p and user_id = auth.uid()) $$;
alter table public.ide_projects enable row level security;
alter table public.ide_collab enable row level security;
drop policy if exists "my and shared projects" on public.ide_projects;
drop policy if exists "new projects" on public.ide_projects;
drop policy if exists "edit projects" on public.ide_projects;
drop policy if exists "delete own projects" on public.ide_projects;
-- owner = auth.uid() first: ide_can() can't see a row inserted by the same statement (insert ... returning)
create policy "my and shared projects" on public.ide_projects for select to authenticated using (owner = auth.uid() or ide_can(id));
create policy "new projects" on public.ide_projects for insert to authenticated with check (owner = auth.uid());
create policy "edit projects" on public.ide_projects for update to authenticated using (owner = auth.uid() or ide_can(id)) with check (owner = auth.uid() or ide_can(id));
create policy "delete own projects" on public.ide_projects for delete to authenticated using (owner = auth.uid());
drop policy if exists "see project people" on public.ide_collab;
drop policy if exists "owner shares project" on public.ide_collab;
create policy "see project people" on public.ide_collab for select to authenticated using (ide_can(project_id));
create policy "owner shares project" on public.ide_collab for delete to authenticated
  using (exists (select 1 from ide_projects p where p.id = project_id and p.owner = auth.uid()) or user_id = auth.uid());
revoke all on public.ide_projects, public.ide_collab from anon, authenticated;
grant select, insert, delete on public.ide_projects to authenticated;
grant update (name, files, updated_at, updated_by) on public.ide_projects to authenticated;
grant select, delete on public.ide_collab to authenticated;
create or replace function public.ide_share(p_project uuid, p_username text) returns void language plpgsql security definer set search_path = public as $$
declare u uuid := cb_user_id(p_username);
begin
  if not exists (select 1 from ide_projects where id = p_project and owner = auth.uid()) then raise exception 'Only the owner can share a project' using errcode = '42501'; end if;
  if u is null then raise exception 'No Cinnabar account is called %', p_username; end if;
  insert into ide_collab (project_id, user_id) values (p_project, u) on conflict do nothing;
end $$;
revoke all on function public.ide_share(uuid, text), public.ide_can(uuid) from public, anon;
grant execute on function public.ide_share(uuid, text), public.ide_can(uuid) to authenticated;

-- write limits (db/ratelimit.sql): table, per minute, per day
do $$ declare t record; begin
  for t in select * from (values ('mc_media', 5, 60), ('mc_comments', 20, 1000), ('mc_votes', 60, 5000), ('mc_subs', 30, 500),
    ('mc_playlists', 10, 200), ('mc_reports', 5, 50), ('ide_projects', 10, 200)) as x(tbl, per_min, per_day) loop
    execute format('drop trigger if exists cb_throttle on public.%I', t.tbl);
    execute format('create trigger cb_throttle before insert on public.%I for each row execute function public.cb_throttle(%s, %s)', t.tbl, t.per_min, t.per_day);
  end loop;
end $$;
do $$ begin
  begin alter publication supabase_realtime add table public.mc_comments; exception when others then null; end;
  begin alter publication supabase_realtime add table public.ide_projects; exception when others then null; end;
end $$;
