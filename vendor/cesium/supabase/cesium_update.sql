-- Cesium update. Run this if you already ran an older cesium_setup.sql. Safe to run more than once.
begin;

-- ===================== 20261011000900_no_email_verification.sql =====================
-- Cesium does not use email verification: every new account is confirmed the moment it is created,
-- so students and teachers can log in right away even if "Confirm email" is left on in the dashboard.
create or replace function public.auto_confirm_email()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  if new.email_confirmed_at is null then
    new.email_confirmed_at := now();
  end if;
  return new;
end;
$$;

revoke execute on function public.auto_confirm_email() from public, anon, authenticated;

drop trigger if exists on_auth_user_auto_confirm on auth.users;
create trigger on_auth_user_auto_confirm
  before insert on auth.users
  for each row execute function public.auto_confirm_email();

-- Confirm anyone who already signed up and got stuck waiting for an email.
update auth.users set email_confirmed_at = now() where email_confirmed_at is null;

-- ===================== 20261011001000_admin.sql =====================
-- =============================================================================
-- Admin panel
-- The account named "metalworks" is the site admin. The first profile created with that
-- name becomes admin; after that the name is reserved so nobody else can take it.
-- Admins can also grant admin to other accounts from the panel.
-- =============================================================================

alter table public.profiles add column if not exists is_admin boolean not null default false;
-- (profiles UPDATE is granted per-column to authenticated, so users can never set is_admin themselves.)

create or replace function public.is_admin()
returns boolean language sql stable security definer set search_path = '' as $$
  select coalesce((select is_admin from public.profiles where id = (select auth.uid())), false);
$$;
grant execute on function public.is_admin() to authenticated;

create or replace function public._require_admin()
returns void language plpgsql stable security definer set search_path = '' as $$
begin
  if not public.is_admin() then
    raise exception 'Admins only' using errcode = '42501';
  end if;
end;
$$;
revoke execute on function public._require_admin() from public, anon, authenticated;

-- Reserved admin name -----------------------------------------------------------
create or replace function public.profiles_admin_name()
returns trigger language plpgsql security definer set search_path = '' as $$
declare
  v_is_reserved boolean := lower(trim(new.display_name)) = 'metalworks';
begin
  if tg_op = 'INSERT' then
    if v_is_reserved then
      if not exists (select 1 from public.profiles where is_admin) then
        new.is_admin := true;
      else
        new.display_name := 'Player ' || lpad((floor(random() * 10000))::int::text, 4, '0');
      end if;
    end if;
  elsif tg_op = 'UPDATE' then
    if v_is_reserved and lower(trim(old.display_name)) <> 'metalworks' and not old.is_admin then
      raise exception 'That name is reserved' using errcode = 'P0001';
    end if;
  end if;
  return new;
end;
$$;

drop trigger if exists profiles_admin_name on public.profiles;
create trigger profiles_admin_name
  before insert or update of display_name on public.profiles
  for each row execute function public.profiles_admin_name();

-- If "metalworks" already signed up before this ran, make the oldest one admin.
update public.profiles set is_admin = true
 where id = (select id from public.profiles where lower(trim(display_name)) = 'metalworks' order by created_at limit 1)
   and not exists (select 1 from public.profiles where is_admin);

-- Overview ------------------------------------------------------------------------
create or replace function public.admin_stats()
returns jsonb language plpgsql stable security definer set search_path = '' as $$
begin
  perform public._require_admin();
  return jsonb_build_object(
    'users', (select count(*) from public.profiles),
    'students', (select count(*) from public.profiles where role = 'student'),
    'teachers', (select count(*) from public.profiles where role = 'teacher'),
    'admins', (select count(*) from public.profiles where is_admin),
    'classes', (select count(*) from public.classes where archived_at is null),
    'sets', (select count(*) from public.question_sets),
    'questions', (select count(*) from public.questions),
    'assignments', (select count(*) from public.assignments),
    'attempts', (select count(*) from public.attempts),
    'live_now', (select count(*) from public.live_sessions where status in ('lobby', 'running')),
    'live_total', (select count(*) from public.live_sessions),
    'messages', (select count(*) from public.chat_messages),
    'open_reports', (select count(*) from public.reports where status = 'open'),
    'coins', (select coalesce(sum(coins), 0) from public.profiles)
  );
end;
$$;

-- Users ---------------------------------------------------------------------------
create or replace function public.admin_list_users(p_search text default '', p_limit integer default 100)
returns table (
  id uuid, display_name text, email text, role text, is_admin boolean, coins integer,
  classes integer, created_at timestamptz, last_sign_in_at timestamptz
)
language plpgsql stable security definer set search_path = '' as $$
begin
  perform public._require_admin();
  return query
    select p.id, p.display_name, u.email::text, p.role, p.is_admin, p.coins,
           ((select count(*) from public.class_members m where m.user_id = p.id)
             + (select count(*) from public.classes c where c.teacher_id = p.id))::integer,
           p.created_at, u.last_sign_in_at
      from public.profiles p
      join auth.users u on u.id = p.id
     where coalesce(p_search, '') = ''
        or p.display_name ilike '%' || p_search || '%'
        or u.email ilike '%' || p_search || '%'
     order by p.created_at desc
     limit greatest(1, least(coalesce(p_limit, 100), 500));
end;
$$;

create or replace function public.admin_set_role(p_user uuid, p_role text)
returns void language plpgsql security definer set search_path = '' as $$
begin
  perform public._require_admin();
  if p_role not in ('student', 'teacher') then
    raise exception 'Role must be student or teacher' using errcode = 'P0001';
  end if;
  update public.profiles set role = p_role where id = p_user;
  if not found then raise exception 'User not found' using errcode = 'P0001'; end if;
end;
$$;

create or replace function public.admin_set_admin(p_user uuid, p_value boolean)
returns void language plpgsql security definer set search_path = '' as $$
begin
  perform public._require_admin();
  if not p_value and p_user = (select auth.uid()) then
    raise exception 'You can''t remove your own admin access' using errcode = 'P0001';
  end if;
  update public.profiles set is_admin = p_value where id = p_user;
  if not found then raise exception 'User not found' using errcode = 'P0001'; end if;
end;
$$;

create or replace function public.admin_grant_coins(p_user uuid, p_amount integer)
returns integer language plpgsql security definer set search_path = '' as $$
declare v_now integer;
begin
  perform public._require_admin();
  if p_amount is null or p_amount = 0 or abs(p_amount) > 1000000 then
    raise exception 'Enter an amount between -1,000,000 and 1,000,000' using errcode = 'P0001';
  end if;
  select coins into v_now from public.profiles where id = p_user;
  if v_now is null then raise exception 'User not found' using errcode = 'P0001'; end if;
  -- never take a balance below zero
  return public._add_coins(p_user, greatest(p_amount, -v_now), 'admin_grant');
end;
$$;

create or replace function public.admin_grant_all_items(p_user uuid)
returns integer language plpgsql security definer set search_path = '' as $$
declare v_count integer;
begin
  perform public._require_admin();
  insert into public.inventory (user_id, item_id)
  select p_user, i.id from public.items i
  on conflict do nothing;
  get diagnostics v_count = row_count;
  return v_count;
end;
$$;

create or replace function public.admin_reset_daily(p_user uuid)
returns void language plpgsql security definer set search_path = '' as $$
begin
  perform public._require_admin();
  update public.profiles set last_daily_claim = null where id = p_user;
end;
$$;

create or replace function public.admin_delete_user(p_user uuid)
returns void language plpgsql security definer set search_path = '' as $$
begin
  perform public._require_admin();
  if p_user = (select auth.uid()) then
    raise exception 'Use Settings to delete your own account' using errcode = 'P0001';
  end if;
  delete from auth.users where id = p_user;
end;
$$;

-- Test accounts: real logins with a shared password, for trying the student/teacher side
-- in a private window and for filling a class so Team Play and Live Play have players.
create or replace function public.admin_create_test_users(p_count integer, p_role text default 'student', p_class uuid default null)
returns table (email text, display_name text)
language plpgsql security definer set search_path = '' as $$
declare
  v_names text[] := array['Ada','Bohr','Curie','Dalton','Euler','Faraday','Gauss','Hopper','Joule','Kepler','Lovelace','Maxwell',
                          'Newton','Ohm','Pascal','Raman','Sagan','Tesla','Volta','Watt','Yalow','Noether','Planck','Turing'];
  v_code text := (select value from public.app_config where key = 'teacher_signup_code');
  v_id uuid;
  v_email text;
  v_name text;
  v_tag text := lower(substr(md5(random()::text), 1, 5));
  i integer;
begin
  perform public._require_admin();
  if p_role not in ('student', 'teacher') then raise exception 'Role must be student or teacher' using errcode = 'P0001'; end if;
  if p_count is null or p_count < 1 or p_count > 40 then raise exception 'Create between 1 and 40 at a time' using errcode = 'P0001'; end if;
  if p_class is not null and not exists (select 1 from public.classes where id = p_class) then
    raise exception 'Class not found' using errcode = 'P0001';
  end if;
  for i in 1..p_count loop
    v_id := gen_random_uuid();
    v_name := v_names[1 + ((i - 1) % array_length(v_names, 1))] || ' (test)';
    v_email := format('test-%s-%s@cesium.test', v_tag, i);
    insert into auth.users (
      instance_id, id, aud, role, email, encrypted_password, email_confirmed_at,
      raw_app_meta_data, raw_user_meta_data, created_at, updated_at,
      confirmation_token, recovery_token, email_change_token_new, email_change
    ) values (
      '00000000-0000-0000-0000-000000000000', v_id, 'authenticated', 'authenticated', v_email,
      extensions.crypt('cesiumtest', extensions.gen_salt('bf')), now(),
      '{"provider":"email","providers":["email"]}'::jsonb,
      jsonb_build_object('role', p_role, 'display_name', v_name, 'teacher_code', coalesce(v_code, '')),
      now(), now(), '', '', '', ''
    );
    insert into auth.identities (id, user_id, provider_id, identity_data, provider, last_sign_in_at, created_at, updated_at)
    values (gen_random_uuid(), v_id, v_id::text,
            jsonb_build_object('sub', v_id::text, 'email', v_email, 'email_verified', true),
            'email', now(), now(), now());
    if p_class is not null and p_role = 'student' then
      insert into public.class_members (class_id, user_id) values (p_class, v_id) on conflict do nothing;
    end if;
    email := v_email;
    display_name := v_name;
    return next;
  end loop;
end;
$$;

create or replace function public.admin_delete_test_users()
returns integer language plpgsql security definer set search_path = '' as $$
declare v_count integer;
begin
  perform public._require_admin();
  delete from auth.users where email like 'test-%@cesium.test';
  get diagnostics v_count = row_count;
  return v_count;
end;
$$;

-- Classes -------------------------------------------------------------------------
create or replace function public.admin_list_classes()
returns table (
  id uuid, name text, period text, code text, color text, teacher_id uuid, teacher_name text,
  students integer, assignments integer, archived boolean, created_at timestamptz, i_am_member boolean
)
language plpgsql stable security definer set search_path = '' as $$
begin
  perform public._require_admin();
  return query
    select c.id, c.name, c.period::text, c.code, c.color, c.teacher_id, t.display_name,
           (select count(*) from public.class_members m where m.class_id = c.id)::integer,
           (select count(*) from public.assignments a where a.class_id = c.id)::integer,
           c.archived_at is not null, c.created_at,
           exists (select 1 from public.class_members m where m.class_id = c.id and m.user_id = (select auth.uid()))
      from public.classes c
      join public.profiles t on t.id = c.teacher_id
     order by c.created_at desc;
end;
$$;

create or replace function public.admin_join_class(p_class uuid)
returns void language plpgsql security definer set search_path = '' as $$
begin
  perform public._require_admin();
  if exists (select 1 from public.classes where id = p_class and teacher_id = (select auth.uid())) then
    raise exception 'You teach this class' using errcode = 'P0001';
  end if;
  insert into public.class_members (class_id, user_id) values (p_class, (select auth.uid())) on conflict do nothing;
end;
$$;

create or replace function public.admin_leave_class(p_class uuid)
returns void language plpgsql security definer set search_path = '' as $$
begin
  perform public._require_admin();
  delete from public.class_members where class_id = p_class and user_id = (select auth.uid());
end;
$$;

create or replace function public.admin_end_live_sessions()
returns integer language plpgsql security definer set search_path = '' as $$
declare v_count integer;
begin
  perform public._require_admin();
  -- "cancelled" is a legal move from every open state; no results are saved for these.
  update public.live_sessions set status = 'cancelled'
   where status in ('lobby', 'running', 'scheduled');
  get diagnostics v_count = row_count;
  return v_count;
end;
$$;

-- Site settings -------------------------------------------------------------------
create or replace function public.admin_get_settings()
returns jsonb language plpgsql stable security definer set search_path = '' as $$
begin
  perform public._require_admin();
  return jsonb_build_object(
    'teacher_signup_code', coalesce((select value from public.app_config where key = 'teacher_signup_code'), ''),
    'blocked_words', coalesce((select jsonb_agg(word order by word) from public.blocked_words), '[]'::jsonb)
  );
end;
$$;

create or replace function public.admin_set_teacher_code(p_code text)
returns void language plpgsql security definer set search_path = '' as $$
begin
  perform public._require_admin();
  if coalesce(trim(p_code), '') = '' then
    delete from public.app_config where key = 'teacher_signup_code';
  else
    insert into public.app_config (key, value) values ('teacher_signup_code', trim(p_code))
    on conflict (key) do update set value = excluded.value;
  end if;
end;
$$;

create or replace function public.admin_set_blocked_word(p_word text, p_blocked boolean)
returns void language plpgsql security definer set search_path = '' as $$
declare v_word text := lower(trim(p_word));
begin
  perform public._require_admin();
  if char_length(v_word) not between 2 and 40 then
    raise exception 'Words must be 2 to 40 characters' using errcode = 'P0001';
  end if;
  if p_blocked then
    insert into public.blocked_words (word) values (v_word) on conflict do nothing;
  else
    delete from public.blocked_words where word = v_word;
  end if;
end;
$$;

-- Execute grants: these all check is_admin() themselves.
do $$
declare f text;
begin
  foreach f in array array[
    'admin_stats()', 'admin_list_users(text, integer)', 'admin_set_role(uuid, text)', 'admin_set_admin(uuid, boolean)',
    'admin_grant_coins(uuid, integer)', 'admin_grant_all_items(uuid)', 'admin_reset_daily(uuid)', 'admin_delete_user(uuid)',
    'admin_create_test_users(integer, text, uuid)', 'admin_delete_test_users()', 'admin_list_classes()',
    'admin_join_class(uuid)', 'admin_leave_class(uuid)', 'admin_end_live_sessions()', 'admin_get_settings()',
    'admin_set_teacher_code(text)', 'admin_set_blocked_word(text, boolean)'
  ] loop
    execute format('revoke execute on function public.%s from public, anon', f);
    execute format('grant execute on function public.%s to authenticated', f);
  end loop;
end;
$$;

-- ===================== 20261011001100_retire_ffa.sql =====================
-- FFA Fight has been removed. New games can't use it; any open FFA lobbies are cancelled.
create or replace function public.valid_mode(p_play_type text, p_mode text)
returns boolean language sql immutable as $$
  select case p_play_type
    when 'solo' then p_mode in ('classic','vault','nitro','tycoon','speedrun')
    when 'team' then p_mode in ('classic','nitro_relay','territory','team_vault')
    when 'live' then p_mode in ('stock_rush','head2head','vault','nitro','tug_of_war','tycoon','territory')
    else false end;
$$;

update public.live_sessions set status = 'cancelled'
 where mode = 'ffa_fight' and status in ('scheduled', 'lobby', 'running');

-- ===================== 20261011001200_fk_indexes.sql =====================
-- Indexes for foreign keys: keeps deletes (accounts, classes) and per-user lookups fast as data grows.
create index if not exists assignments_category_id_idx on public.assignments (category_id);
create index if not exists assignments_created_by_idx on public.assignments (created_by);
create index if not exists assignments_live_session_id_idx on public.assignments (live_session_id);
create index if not exists attempt_answers_question_id_idx on public.attempt_answers (question_id);
create index if not exists attempts_team_id_idx on public.attempts (team_id);
create index if not exists chat_messages_author_id_idx on public.chat_messages (author_id);
create index if not exists chat_messages_deleted_by_idx on public.chat_messages (deleted_by);
create index if not exists class_visits_class_id_idx on public.class_visits (class_id);
create index if not exists grades_updated_by_idx on public.grades (updated_by);
create index if not exists inventory_item_id_idx on public.inventory (item_id);
create index if not exists live_results_user_id_idx on public.live_results (user_id);
create index if not exists live_sessions_assignment_id_idx on public.live_sessions (assignment_id);
create index if not exists live_sessions_host_id_idx on public.live_sessions (host_id);
create index if not exists live_sessions_set_id_idx on public.live_sessions (set_id);
create index if not exists moderation_log_moderator_id_idx on public.moderation_log (moderator_id);
create index if not exists moderation_log_target_user_idx on public.moderation_log (target_user);
create index if not exists pack_items_item_id_idx on public.pack_items (item_id);
create index if not exists profiles_equipped_background_idx on public.profiles (equipped_background);
create index if not exists profiles_equipped_body_idx on public.profiles (equipped_body);
create index if not exists profiles_equipped_face_idx on public.profiles (equipped_face);
create index if not exists profiles_equipped_head_idx on public.profiles (equipped_head);
create index if not exists profiles_equipped_medal_idx on public.profiles (equipped_medal);
create index if not exists question_sets_source_set_id_idx on public.question_sets (source_set_id);
create index if not exists reports_reporter_id_idx on public.reports (reporter_id);
create index if not exists reports_resolved_by_idx on public.reports (resolved_by);
create index if not exists reports_target_user_idx on public.reports (target_user);
create index if not exists stream_likes_user_id_idx on public.stream_likes (user_id);
create index if not exists stream_posts_assignment_id_idx on public.stream_posts (assignment_id);
create index if not exists stream_posts_author_id_idx on public.stream_posts (author_id);
create index if not exists stream_posts_live_session_id_idx on public.stream_posts (live_session_id);
create index if not exists stream_replies_author_id_idx on public.stream_replies (author_id);
create index if not exists stream_replies_class_id_idx on public.stream_replies (class_id);
create index if not exists team_events_target_team_id_idx on public.team_events (target_team_id);
create index if not exists team_events_team_id_idx on public.team_events (team_id);
create index if not exists team_events_user_id_idx on public.team_events (user_id);
create index if not exists team_members_user_id_idx on public.team_members (user_id);
create index if not exists team_tiles_claimed_by_idx on public.team_tiles (claimed_by);
create index if not exists team_tiles_team_id_idx on public.team_tiles (team_id);

-- ===================== 20261011001300_teachers_create_only.sql =====================
-- Teachers never join classes; they only create them. This also applies to the admin
-- "join any class" tool: switch your own view to student first.
create or replace function public.admin_join_class(p_class uuid)
returns void language plpgsql security definer set search_path = '' as $$
begin
  perform public._require_admin();
  if public.is_teacher() then
    raise exception 'Teachers can''t join classes. Switch to the student view first.' using errcode = 'P0001';
  end if;
  insert into public.class_members (class_id, user_id) values (p_class, (select auth.uid())) on conflict do nothing;
end;
$$;

commit;
