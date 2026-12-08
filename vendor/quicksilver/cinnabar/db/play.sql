-- Profile pictures, and class games wearing them. Safe to run again, before or after cesium.sql.

-- A small picture (the pages shrink it to 160x160 before saving), kept inline so it works without Storage.
alter table public.profiles add column if not exists photo text;
alter table public.profiles drop constraint if exists profiles_photo_check;
alter table public.profiles add constraint profiles_photo_check check (photo is null or (length(photo) <= 120000 and photo ~ '^data:image/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+$'));
grant update (photo) on public.profiles to authenticated;

create or replace function public.cb_photo_mirror() returns trigger language plpgsql security definer set search_path = public as $$
begin
  if to_regclass('public.ce_profiles') is not null then execute 'update public.ce_profiles set photo = $1 where id = $2' using new.photo, new.id; end if;
  return new;
end $$;
drop trigger if exists cb_photo_mirror on public.profiles;
create trigger cb_photo_mirror after update of photo on public.profiles for each row execute function public.cb_photo_mirror();

create or replace function public.ce_photo_copy() returns trigger language plpgsql security definer set search_path = public as $$
begin new.photo := (select photo from profiles where id = new.id); return new; end $$;

do $$ begin
  if to_regclass('public.ce_profiles') is null then return; end if;
  alter table public.ce_profiles add column if not exists photo text;
  update public.ce_profiles c set photo = p.photo from public.profiles p where p.id = c.id and c.photo is distinct from p.photo;
  drop trigger if exists ce_photo_copy on public.ce_profiles;
  create trigger ce_photo_copy before insert on public.ce_profiles for each row execute function public.ce_photo_copy();
  -- the shop sells hats and backgrounds; every one of them has a price
  update public.ce_items set price = case rarity when 'common' then 40 when 'uncommon' then 80 when 'rare' then 150 when 'epic' then 250 when 'legendary' then 400 else 600 end
    where price is null and slot in ('head', 'background');
  update public.ce_items set price = null where slot in ('face', 'body') and price is not null;
end $$;
-- Server-side SQL (SQL editor, triggers run without a signed-in user) may touch game tables; web requests still need a school account.
do $$ begin
  if to_regclass('public.ce_profiles') is null then return; end if;
  create or replace function public.ce_is_edu() returns boolean language sql stable security definer set search_path = '' as $f$
    select case when (select auth.uid()) is null and coalesce(nullif(current_setting('role', true), ''), 'none') not in ('anon', 'authenticated')
      then true else coalesce((select edu from public.profiles where id = (select auth.uid())), false) end $f$;
end $$;
do $$ begin
  if to_regclass('public.ce_profiles') is null then return; end if;
  alter table public.ce_profiles alter column avatar_color set default '#e2361f';
  update public.ce_profiles set avatar_color = '#e2361f' where lower(avatar_color) in ('#7b4dff', '#6440c8', '#a68bff', '#8a5cf6', '#6b46e0');
  alter table public.ce_question_sets alter column color set default '#e2361f';
  update public.ce_question_sets set color = '#e2361f' where lower(color) in ('#6440c8', '#7b4dff');
  alter table public.ce_classes alter column color set default '#e2361f';
  update public.ce_classes set color = '#e2361f' where lower(color) in ('#6440c8', '#7b4dff', '#8a5cf6');
end $$;

-- Starting a live game ends the host's own leftover one (or any left open over 3 hours) instead of blocking; game errors say Play, not Cesium.
do $$ declare r record; d text; begin
  for r in select p.oid from pg_proc p join pg_namespace n on n.oid = p.pronamespace
           where n.nspname = 'public' and (p.prosrc like '%Cesium%' or p.proname = 'ce_create_live_session') loop
    d := pg_get_functiondef(r.oid);
    d := replace(d, 'Cesium is for education accounts', 'Games are for school accounts');
    d := replace(d, 'Cesium user', 'Player');
    if d like '%This class already has a live game going%' and d not like '%leftover%' then
      d := replace(d, '  if v_status = ''lobby'' and exists (', '  if v_status = ''lobby'' then  -- leftover games
    update public.ce_live_sessions set status = case when status = ''lobby'' then ''cancelled'' else ''ended'' end
     where class_id = p_class and status in (''lobby'',''running'') and (host_id = v_uid or created_at < now() - interval ''3 hours'');
  end if;
  if v_status = ''lobby'' and exists (');
    end if;
    execute d;
  end loop;
end $$;
do $$ begin
  if to_regclass('public.ce_items') is not null then
    update public.ce_items set name = 'Cinnabar Glow', description = 'Glowing blue.' where id = 'bg_cesium';
    update public.ce_items set description = 'Teaches with Cinnabar.' where description = 'Teaches on Cesium.';
  end if;
end $$;

-- Class games use Cinnabar quizzes: a Forms quiz becomes the question set for a game, rebuilt from the quiz each time.
-- Multiple choice and checkbox questions become choice questions; short answers with an answer key become typed ones.
do $$ begin
  if to_regclass('public.ce_question_sets') is not null then
    alter table public.ce_question_sets add column if not exists form_id uuid references public.fm_forms(id) on delete cascade;
    create unique index if not exists ce_question_sets_form_idx on public.ce_question_sets (form_id) where form_id is not null;
  end if;
end $$;
create or replace function public.cr_form_to_set(p_form uuid) returns uuid language plpgsql security definer set search_path = public as $$
declare v_uid uuid := auth.uid(); f fm_forms; v_set uuid; q jsonb; v_q uuid; n int := 0; v_opts text[]; v_idx int[]; v_acc text[];
begin
  select * into f from fm_forms where id = p_form;
  if not found or f.owner is distinct from v_uid then raise exception 'That quiz isn''t yours' using errcode = '42501'; end if;
  if not exists (select 1 from ce_profiles where id = v_uid) then perform cr_play_member(null, v_uid, 'teacher'); end if;
  select id into v_set from ce_question_sets where form_id = p_form;
  if v_set is null then
    insert into ce_question_sets (owner_id, title, subject, color, form_id)
    values (v_uid, left(coalesce(nullif(trim(f.title), ''), 'Quiz'), 80), 'Quiz', '#e2361f', p_form) returning id into v_set;
  else
    update ce_question_sets set title = left(coalesce(nullif(trim(f.title), ''), 'Quiz'), 80) where id = v_set;
    delete from ce_questions where set_id = v_set;
  end if;
  for q in select * from jsonb_array_elements(f.questions) loop
    if q ->> 'kind' in ('choice', 'checks') and jsonb_typeof(q -> 'options') = 'array' and jsonb_array_length(q -> 'options') between 2 and 6 then
      v_opts := array(select left(coalesce(nullif(trim(x), ''), '—'), 200) from jsonb_array_elements_text(q -> 'options') x);
      v_idx := array(select (o.ord - 1)::int from jsonb_array_elements_text(q -> 'options') with ordinality o(val, ord)
                     where (q ->> 'kind' = 'choice' and o.val = q ->> 'answer') or (q ->> 'kind' = 'checks' and jsonb_typeof(q -> 'answer') = 'array' and q -> 'answer' ? o.val));
      continue when coalesce(array_length(v_idx, 1), 0) = 0;
      insert into ce_questions (set_id, position, kind, prompt, choices) values (v_set, n, 'mc', left(coalesce(nullif(trim(q ->> 'text'), ''), 'Question'), 500), v_opts) returning id into v_q;
      insert into ce_question_keys (question_id, set_id, correct_choices) values (v_q, v_set, v_idx); n := n + 1;
    elsif q ->> 'kind' = 'short' and nullif(trim(q ->> 'answer'), '') is not null then
      v_acc := array(select left(trim(x), 200) from unnest(string_to_array(q ->> 'answer', '|')) x where trim(x) <> '');
      insert into ce_questions (set_id, position, kind, prompt, choices) values (v_set, n, 'typed', left(coalesce(nullif(trim(q ->> 'text'), ''), 'Question'), 500), '{}') returning id into v_q;
      insert into ce_question_keys (question_id, set_id, accepted_answers) values (v_q, v_set, v_acc); n := n + 1;
    end if;
  end loop;
  if n = 0 then raise exception 'Games need questions with an answer key: multiple choice, checkboxes or short answer.' using errcode = 'P0001'; end if;
  return v_set;
end $$;
revoke all on function public.cr_form_to_set(uuid) from public, anon;
grant execute on function public.cr_form_to_set(uuid) to authenticated;
