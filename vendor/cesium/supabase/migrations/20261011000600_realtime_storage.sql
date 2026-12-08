-- ============================================================================
-- Cesium — realtime (postgres changes + private broadcast channels) and storage
-- ============================================================================

-- Tables that stream row changes to clients (RLS still applies per subscriber)
do $$
begin
  if not exists (select 1 from pg_publication where pubname = 'supabase_realtime') then
    create publication supabase_realtime;
  end if;
end $$;

alter publication supabase_realtime add table
  public.live_sessions,
  public.chat_messages,
  public.stream_posts,
  public.stream_replies,
  public.stream_likes,
  public.teams,
  public.team_tiles,
  public.team_events;

-- ---------------------------------------------------------------------------
-- Private broadcast channels for live games
--   live:<session>:all          host -> everyone in the class
--   live:<session>:p:<user>     host <-> one player (answers, private info)
-- ---------------------------------------------------------------------------
create or replace function public.live_topic_allowed(p_topic text, p_write boolean)
returns boolean
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  v_parts text[] := string_to_array(coalesce(p_topic, ''), ':');
  v_sid   uuid;
  v_user  uuid;
  v_uid   uuid := (select auth.uid());
  v_s     public.live_sessions;
begin
  if v_uid is null or array_length(v_parts, 1) < 3 or v_parts[1] <> 'live' then
    return false;
  end if;
  begin
    v_sid := v_parts[2]::uuid;
  exception when others then
    return false;
  end;
  select * into v_s from public.live_sessions where id = v_sid;
  if not found or v_s.status not in ('lobby','running','ended') then
    return false;
  end if;
  if v_s.status = 'ended' and (p_write and v_s.host_id <> v_uid) then
    return false;
  end if;

  if v_parts[3] = 'all' and array_length(v_parts, 1) = 3 then
    if p_write then
      return v_s.host_id = v_uid;
    end if;
    return v_s.host_id = v_uid
        or exists (select 1 from public.class_members where class_id = v_s.class_id and user_id = v_uid);
  elsif v_parts[3] = 'p' and array_length(v_parts, 1) = 4 then
    begin
      v_user := v_parts[4]::uuid;
    exception when others then
      return false;
    end;
    return v_s.host_id = v_uid
        or (v_user = v_uid and exists (
              select 1 from public.class_members where class_id = v_s.class_id and user_id = v_uid));
  end if;
  return false;
end;
$$;

create policy "cesium live channels: read" on realtime.messages
  for select to authenticated
  using (realtime.messages.extension in ('broadcast','presence')
         and public.live_topic_allowed((select realtime.topic()), false));

create policy "cesium live channels: write" on realtime.messages
  for insert to authenticated
  with check (realtime.messages.extension in ('broadcast','presence')
              and public.live_topic_allowed((select realtime.topic()), true));

-- ---------------------------------------------------------------------------
-- Storage: question images and class banners (public read, owner write)
-- ---------------------------------------------------------------------------
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values
  ('set-images',    'set-images',    true, 5242880, array['image/png','image/jpeg','image/gif','image/webp']),
  ('class-banners', 'class-banners', true, 5242880, array['image/png','image/jpeg','image/gif','image/webp'])
on conflict (id) do update
  set public = excluded.public,
      file_size_limit = excluded.file_size_limit,
      allowed_mime_types = excluded.allowed_mime_types;

create policy "cesium images: teachers upload to own folder" on storage.objects
  for insert to authenticated
  with check (bucket_id in ('set-images','class-banners')
              and (storage.foldername(name))[1] = (select auth.uid())::text
              and public.is_teacher());

create policy "cesium images: owners update" on storage.objects
  for update to authenticated
  using (bucket_id in ('set-images','class-banners') and (storage.foldername(name))[1] = (select auth.uid())::text);

create policy "cesium images: owners delete" on storage.objects
  for delete to authenticated
  using (bucket_id in ('set-images','class-banners') and (storage.foldername(name))[1] = (select auth.uid())::text);

-- Class banners are an optional custom image URL on the class
alter table public.classes add column banner_url text check (banner_url is null or char_length(banner_url) <= 1000);
grant update (banner_url) on public.classes to authenticated;
