-- ============================================================================
-- Cesium — classes, membership, grading structure
-- ============================================================================

create table public.classes (
  id                uuid primary key default gen_random_uuid(),
  teacher_id        uuid not null references public.profiles(id) on delete cascade,
  name              text not null check (char_length(trim(name)) between 1 and 60),
  period            text not null check (char_length(trim(period)) between 1 and 12),
  is_weighted       boolean not null default false,   -- AP / dual-credit
  color             text not null default '#6440c8' check (color ~ '^#[0-9a-fA-F]{6}$'),
  theme             text not null default 'atom',     -- thumbnail art preset
  code              text not null unique check (code ~ '^[A-Z2-9]{6}$'),
  chat_enabled      boolean not null default true,
  students_can_post boolean not null default false,
  banned_words      text[] not null default '{}',
  archived_at       timestamptz,
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now()
);
create index classes_teacher_idx on public.classes (teacher_id);
alter table public.classes enable row level security;

create table public.class_members (
  class_id    uuid not null references public.classes(id) on delete cascade,
  user_id     uuid not null references public.profiles(id) on delete cascade,
  joined_at   timestamptz not null default now(),
  muted_until timestamptz,
  primary key (class_id, user_id)
);
create index class_members_user_idx on public.class_members (user_id);
alter table public.class_members enable row level security;

create table public.class_visits (
  user_id    uuid not null references public.profiles(id) on delete cascade,
  class_id   uuid not null references public.classes(id) on delete cascade,
  visited_at timestamptz not null default now(),
  primary key (user_id, class_id)
);
alter table public.class_visits enable row level security;

create table public.grading_periods (
  id        uuid primary key default gen_random_uuid(),
  class_id  uuid not null references public.classes(id) on delete cascade,
  name      text not null check (char_length(trim(name)) between 1 and 30),
  starts_on date not null,
  ends_on   date not null,
  position  integer not null default 0,
  check (ends_on >= starts_on)
);
create index grading_periods_class_idx on public.grading_periods (class_id);
alter table public.grading_periods enable row level security;

create table public.grade_categories (
  id          uuid primary key default gen_random_uuid(),
  class_id    uuid not null references public.classes(id) on delete cascade,
  name        text not null check (char_length(trim(name)) between 1 and 40),
  weight      numeric(5,2) not null default 0 check (weight >= 0 and weight <= 100),
  drop_lowest integer not null default 0 check (drop_lowest >= 0 and drop_lowest <= 10),
  position    integer not null default 0
);
create index grade_categories_class_idx on public.grade_categories (class_id);
alter table public.grade_categories enable row level security;

-- ---------------------------------------------------------------------------
-- Access helpers (security definer to avoid RLS recursion)
-- ---------------------------------------------------------------------------
create or replace function public.is_teacher()
returns boolean language sql stable security definer set search_path = '' as $$
  select exists (select 1 from public.profiles where id = (select auth.uid()) and role = 'teacher');
$$;

create or replace function public.is_class_teacher(p_class uuid)
returns boolean language sql stable security definer set search_path = '' as $$
  select exists (select 1 from public.classes where id = p_class and teacher_id = (select auth.uid()));
$$;

create or replace function public.is_class_student(p_class uuid)
returns boolean language sql stable security definer set search_path = '' as $$
  select exists (select 1 from public.class_members where class_id = p_class and user_id = (select auth.uid()));
$$;

create or replace function public.can_access_class(p_class uuid)
returns boolean language sql stable security definer set search_path = '' as $$
  select public.is_class_teacher(p_class) or public.is_class_student(p_class);
$$;

-- True if the current user and p_other are in at least one class together.
create or replace function public.shares_class(p_other uuid)
returns boolean language sql stable security definer set search_path = '' as $$
  select exists (
    select 1
      from public.class_members a
      join public.class_members b on b.class_id = a.class_id
     where a.user_id = (select auth.uid()) and b.user_id = p_other
  ) or exists (
    select 1 from public.classes c join public.class_members m on m.class_id = c.id
     where (c.teacher_id = (select auth.uid()) and m.user_id = p_other)
        or (c.teacher_id = p_other and m.user_id = (select auth.uid()))
  );
$$;

create or replace function public.is_muted(p_class uuid)
returns boolean language sql stable security definer set search_path = '' as $$
  select exists (select 1 from public.class_members
                  where class_id = p_class and user_id = (select auth.uid())
                    and muted_until is not null and muted_until > now());
$$;

-- ---------------------------------------------------------------------------
-- Policies
-- ---------------------------------------------------------------------------
create policy "profiles: read self and classmates" on public.profiles
  for select to authenticated
  using (id = (select auth.uid()) or public.shares_class(id));
create policy "profiles: update self" on public.profiles
  for update to authenticated
  using (id = (select auth.uid())) with check (id = (select auth.uid()));

create policy "classes: members read" on public.classes
  for select to authenticated using (teacher_id = (select auth.uid()) or public.is_class_student(id));
create policy "classes: teacher updates" on public.classes
  for update to authenticated
  using (teacher_id = (select auth.uid())) with check (teacher_id = (select auth.uid()));
create policy "classes: teacher deletes" on public.classes
  for delete to authenticated using (teacher_id = (select auth.uid()));
-- inserts happen through create_class()
revoke insert, update on public.classes from anon, authenticated;
grant update (name, period, is_weighted, color, theme, chat_enabled, students_can_post,
              banned_words, archived_at) on public.classes to authenticated;

create policy "class_members: read roster" on public.class_members
  for select to authenticated using (public.can_access_class(class_id));
create policy "class_members: teacher removes or student leaves" on public.class_members
  for delete to authenticated
  using (public.is_class_teacher(class_id) or user_id = (select auth.uid()));
create policy "class_members: teacher mutes" on public.class_members
  for update to authenticated
  using (public.is_class_teacher(class_id)) with check (public.is_class_teacher(class_id));
revoke insert on public.class_members from anon, authenticated;
revoke update on public.class_members from authenticated;
grant update (muted_until) on public.class_members to authenticated;

create policy "class_visits: own" on public.class_visits
  for select to authenticated using (user_id = (select auth.uid()));
revoke insert, update, delete on public.class_visits from anon, authenticated;

create policy "grading_periods: read" on public.grading_periods
  for select to authenticated using (public.can_access_class(class_id));
create policy "grading_periods: teacher writes" on public.grading_periods
  for all to authenticated
  using (public.is_class_teacher(class_id)) with check (public.is_class_teacher(class_id));

create policy "grade_categories: read" on public.grade_categories
  for select to authenticated using (public.can_access_class(class_id));
create policy "grade_categories: teacher writes" on public.grade_categories
  for all to authenticated
  using (public.is_class_teacher(class_id)) with check (public.is_class_teacher(class_id));

-- ---------------------------------------------------------------------------
-- Triggers
-- ---------------------------------------------------------------------------
create or replace function public.touch_updated_at()
returns trigger language plpgsql as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

create trigger classes_touch before update on public.classes
  for each row execute function public.touch_updated_at();

create or replace function public.classes_validate()
returns trigger language plpgsql security definer set search_path = '' as $$
begin
  new.name := trim(new.name);
  new.period := trim(new.period);
  if public.has_blocked_word(new.name) then
    raise exception 'Class name contains a blocked word' using errcode = 'P0001';
  end if;
  new.banned_words := coalesce(
    (select array_agg(distinct lower(trim(w))) from unnest(new.banned_words) w where char_length(trim(w)) between 2 and 40),
    '{}');
  return new;
end;
$$;
create trigger classes_validate before insert or update on public.classes
  for each row execute function public.classes_validate();

-- ---------------------------------------------------------------------------
-- RPCs
-- ---------------------------------------------------------------------------
create or replace function public.generate_class_code()
returns text language plpgsql volatile set search_path = '' as $$
declare
  v_alphabet constant text := 'ABCDEFGHJKMNPQRSTUVWXYZ23456789';
  v_code text;
  i int;
begin
  loop
    v_code := '';
    for i in 1..6 loop
      v_code := v_code || substr(v_alphabet, 1 + floor(random() * length(v_alphabet))::int, 1);
    end loop;
    exit when not exists (select 1 from public.classes where code = v_code);
  end loop;
  return v_code;
end;
$$;

-- Picks the palette color least used by the teacher's existing classes.
create or replace function public.pick_class_color(p_teacher uuid)
returns text language sql stable set search_path = '' as $$
  with palette(color, ord) as (
    values ('#6440c8',1),('#d65db1',2),('#2f9e8f',3),('#e07a2e',4),('#3b7dd8',5),
           ('#c8404f',6),('#8a5cf6',7),('#4c9a2a',8),('#b8860b',9),('#0f8fb3',10)
  )
  select p.color
    from palette p
    left join public.classes c on c.teacher_id = p_teacher and lower(c.color) = p.color and c.archived_at is null
   group by p.color, p.ord
   order by count(c.id), p.ord
   limit 1;
$$;

create or replace function public.create_class(p_name text, p_period text, p_weighted boolean default false)
returns public.classes
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid   uuid := (select auth.uid());
  v_class public.classes;
  v_year  int;
  v_start date;
  v_themes constant text[] := array['atom','flask','book','globe','calc','palette','music','dna','rocket','code'];
begin
  if v_uid is null then raise exception 'Not signed in' using errcode = '28000'; end if;
  if not public.is_teacher() then
    raise exception 'Only teachers can create classes' using errcode = '42501';
  end if;
  if (select count(*) from public.classes where teacher_id = v_uid and archived_at is null) >= 30 then
    raise exception 'You can have at most 30 active classes' using errcode = 'P0001';
  end if;

  insert into public.classes (teacher_id, name, period, is_weighted, code, color, theme)
  values (v_uid, p_name, p_period, coalesce(p_weighted, false), public.generate_class_code(),
          public.pick_class_color(v_uid),
          v_themes[1 + floor(random() * array_length(v_themes, 1))::int])
  returning * into v_class;

  -- Default Skyward-style categories
  insert into public.grade_categories (class_id, name, weight, position) values
    (v_class.id, 'Daily Work', 30, 0),
    (v_class.id, 'Practice',   20, 1),
    (v_class.id, 'Quizzes',    20, 2),
    (v_class.id, 'Tests',      30, 3);

  -- Default grading periods: four quarters of the current school year (Aug–May)
  v_year := extract(year from now())::int - case when extract(month from now()) < 7 then 1 else 0 end;
  v_start := make_date(v_year, 8, 1);
  insert into public.grading_periods (class_id, name, starts_on, ends_on, position) values
    (v_class.id, 'Q1', v_start,                          make_date(v_year, 10, 15), 0),
    (v_class.id, 'Q2', make_date(v_year, 10, 16),        make_date(v_year, 12, 31), 1),
    (v_class.id, 'Q3', make_date(v_year + 1, 1, 1),      make_date(v_year + 1, 3, 15), 2),
    (v_class.id, 'Q4', make_date(v_year + 1, 3, 16),     make_date(v_year + 1, 6, 30), 3);

  insert into public.class_visits (user_id, class_id) values (v_uid, v_class.id);
  return v_class;
end;
$$;

create or replace function public.join_class(p_code text)
returns public.classes
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid   uuid := (select auth.uid());
  v_class public.classes;
begin
  if v_uid is null then raise exception 'Not signed in' using errcode = '28000'; end if;
  if public.is_teacher() then
    raise exception 'Teacher accounts cannot join classes as students' using errcode = 'P0001';
  end if;
  select * into v_class from public.classes
   where code = upper(regexp_replace(coalesce(p_code, ''), '[^A-Za-z0-9]', '', 'g'))
     and archived_at is null;
  if not found then
    raise exception 'No class found with that code' using errcode = 'P0002';
  end if;
  if exists (select 1 from public.class_members where class_id = v_class.id and user_id = v_uid) then
    raise exception 'You are already in this class' using errcode = 'P0001';
  end if;
  if (select count(*) from public.class_members where class_id = v_class.id) >= 99 then
    raise exception 'This class is full' using errcode = 'P0001';
  end if;
  insert into public.class_members (class_id, user_id) values (v_class.id, v_uid);
  insert into public.class_visits (user_id, class_id) values (v_uid, v_class.id)
    on conflict (user_id, class_id) do update set visited_at = now();
  perform public._grant_medal(v_uid, 'medal_welcome');
  return v_class;
end;
$$;

create or replace function public.regenerate_class_code(p_class uuid)
returns text
language plpgsql
security definer
set search_path = ''
as $$
declare v_code text;
begin
  if not public.is_class_teacher(p_class) then
    raise exception 'Not your class' using errcode = '42501';
  end if;
  v_code := public.generate_class_code();
  update public.classes set code = v_code where id = p_class;
  return v_code;
end;
$$;

create or replace function public.record_class_visit(p_class uuid)
returns void
language plpgsql
security definer
set search_path = ''
as $$
begin
  if not public.can_access_class(p_class) then
    return;
  end if;
  insert into public.class_visits (user_id, class_id) values ((select auth.uid()), p_class)
  on conflict (user_id, class_id) do update set visited_at = now();
end;
$$;

-- Teacher-only lookup of a student's email is intentionally NOT provided (privacy).
