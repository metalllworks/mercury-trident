-- Cesium: complete database setup.
-- Paste this whole file into Supabase → SQL Editor → New query, then click Run (once, on a fresh project).
begin;

-- ===================== 20261011000100_core.sql =====================
-- ============================================================================
-- Cesium — core schema: config, profiles, economy (items/packs/inventory)
-- ============================================================================

create extension if not exists pgcrypto with schema extensions;

-- ---------------------------------------------------------------------------
-- App config (server-only; never exposed to clients)
-- ---------------------------------------------------------------------------
create table public.app_config (
  key   text primary key,
  value text not null
);
alter table public.app_config enable row level security;
revoke all on public.app_config from anon, authenticated;
comment on table public.app_config is
  'Server-side settings. Set key ''teacher_signup_code'' to require a code for teacher sign-ups.';

-- ---------------------------------------------------------------------------
-- Word filter (used by chat, stream, display names)
-- ---------------------------------------------------------------------------
create table public.blocked_words (
  word text primary key check (word = lower(word) and char_length(word) between 2 and 40)
);
alter table public.blocked_words enable row level security;
revoke all on public.blocked_words from anon, authenticated;

insert into public.blocked_words (word) values
  ('fuck'),('fucking'),('fucker'),('motherfucker'),('shit'),('shitty'),('bullshit'),('bitch'),('bitches'),
  ('asshole'),('bastard'),('dick'),('dickhead'),('cunt'),('pussy'),('cock'),('whore'),('slut'),('fag'),
  ('faggot'),('retard'),('retarded'),('nigger'),('nigga'),('spic'),('chink'),('kike'),('wetback'),('tranny'),
  ('dyke'),('twat'),('wanker'),('prick'),('douche'),('douchebag'),('jackass'),('dumbass'),('kys'),('porn'),
  ('penis'),('vagina'),('boobs'),('tits'),('nazi'),('rape'),('rapist'),('stfu'),('wtf'),('milf'),('horny');

-- Masks blocked words (whole words, case-insensitive, light leetspeak folding).
-- Returns the cleaned text. Extra words can be passed (per-class lists).
create or replace function public.clean_text(p_text text, p_extra text[] default '{}')
returns text
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  v_out  text := p_text;
  v_word text;
begin
  if p_text is null then
    return null;
  end if;
  for v_word in
    select w.word from public.blocked_words w
    union
    select lower(trim(x)) from unnest(coalesce(p_extra, '{}')) as x where char_length(trim(x)) >= 2
  loop
    -- build a pattern that tolerates common character swaps (a->@/4, i->1/!, o->0, e->3, s->$/5)
    v_out := regexp_replace(
      v_out,
      '(^|[^[:alnum:]])(' ||
        regexp_replace(regexp_replace(regexp_replace(regexp_replace(regexp_replace(
          regexp_replace(v_word, '([.^$*+?()\[\]{}|\\])', '\\\1', 'g'),
          'a', '[a@4]', 'g'), 'i', '[i1!l]', 'g'), 'o', '[o0]', 'g'), 'e', '[e3]', 'g'), 's', '[s$5]', 'g')
      || ')(?=$|[^[:alnum:]])',
      '\1' || repeat('*', char_length(v_word)),
      'gi'
    );
  end loop;
  return v_out;
end;
$$;

create or replace function public.has_blocked_word(p_text text, p_extra text[] default '{}')
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select p_text is not null and public.clean_text(p_text, p_extra) is distinct from p_text;
$$;

-- ---------------------------------------------------------------------------
-- Items, packs (shop catalog)
-- ---------------------------------------------------------------------------
create table public.items (
  id          text primary key check (id ~ '^[a-z0-9_]+$'),
  name        text not null,
  description text not null default '',
  slot        text not null check (slot in ('head','face','body','background','medal')),
  rarity      text not null check (rarity in ('common','uncommon','rare','epic','legendary','mythic')),
  price       integer check (price is null or price > 0),     -- direct-buy price; null = not sold directly
  sort        integer not null default 0
);
alter table public.items enable row level security;
create policy "items are readable by everyone" on public.items for select using (true);

create table public.packs (
  id          text primary key check (id ~ '^[a-z0-9_]+$'),
  name        text not null,
  description text not null default '',
  price       integer not null check (price > 0),
  color       text not null default '#7b4dff',
  sort        integer not null default 0
);
alter table public.packs enable row level security;
create policy "packs are readable by everyone" on public.packs for select using (true);

create table public.pack_items (
  pack_id text not null references public.packs(id) on delete cascade,
  item_id text not null references public.items(id) on delete cascade,
  weight  numeric not null check (weight > 0),
  primary key (pack_id, item_id)
);
alter table public.pack_items enable row level security;
create policy "pack contents are readable by everyone" on public.pack_items for select using (true);

-- ---------------------------------------------------------------------------
-- Profiles
-- ---------------------------------------------------------------------------
create table public.profiles (
  id                  uuid primary key references auth.users(id) on delete cascade,
  role                text not null check (role in ('student','teacher')),
  display_name        text not null check (char_length(trim(display_name)) between 1 and 40),
  bio                 text not null default '' check (char_length(bio) <= 160),
  avatar_color        text not null default '#7b4dff' check (avatar_color ~ '^#[0-9a-fA-F]{6}$'),
  equipped_head       text references public.items(id) on delete set null,
  equipped_face       text references public.items(id) on delete set null,
  equipped_body       text references public.items(id) on delete set null,
  equipped_background text references public.items(id) on delete set null,
  equipped_medal      text references public.items(id) on delete set null,
  coins               integer not null default 0 check (coins >= 0),
  coins_spent         integer not null default 0,
  xp                  integer not null default 0,
  games_played        integer not null default 0,
  games_won           integer not null default 0,
  questions_answered  integer not null default 0,
  questions_correct   integer not null default 0,
  assignments_done    integer not null default 0,
  daily_streak        integer not null default 0,
  last_daily_claim    date,
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now()
);
alter table public.profiles enable row level security;

-- Clients may only edit cosmetic columns; everything else goes through RPCs.
revoke insert, update, delete on public.profiles from anon, authenticated;
grant update (display_name, bio, avatar_color, equipped_head, equipped_face, equipped_body,
              equipped_background, equipped_medal) on public.profiles to authenticated;

create table public.inventory (
  user_id           uuid not null references public.profiles(id) on delete cascade,
  item_id           text not null references public.items(id) on delete cascade,
  quantity          integer not null default 1 check (quantity >= 1),
  first_acquired_at timestamptz not null default now(),
  primary key (user_id, item_id)
);
alter table public.inventory enable row level security;
revoke insert, update, delete on public.inventory from anon, authenticated;
create policy "users read own inventory" on public.inventory
  for select to authenticated using (user_id = (select auth.uid()));

create table public.coin_ledger (
  id         bigint generated always as identity primary key,
  user_id    uuid not null references public.profiles(id) on delete cascade,
  delta      integer not null,
  reason     text not null,
  ref_id     text,
  created_at timestamptz not null default now()
);
create index coin_ledger_user_idx on public.coin_ledger (user_id, created_at desc);
alter table public.coin_ledger enable row level security;
revoke insert, update, delete on public.coin_ledger from anon, authenticated;
create policy "users read own ledger" on public.coin_ledger
  for select to authenticated using (user_id = (select auth.uid()));

-- ---------------------------------------------------------------------------
-- Economy helpers (internal; not callable by clients)
-- ---------------------------------------------------------------------------
create or replace function public._add_coins(p_user uuid, p_delta integer, p_reason text, p_ref text default null)
returns integer
language plpgsql
security definer
set search_path = ''
as $$
declare v_new integer;
begin
  if p_delta = 0 then
    select coins into v_new from public.profiles where id = p_user;
    return v_new;
  end if;
  update public.profiles
     set coins = coins + p_delta,
         coins_spent = coins_spent + greatest(-p_delta, 0),
         updated_at = now()
   where id = p_user
  returning coins into v_new;
  if v_new is null then
    raise exception 'profile not found';
  end if;
  insert into public.coin_ledger (user_id, delta, reason, ref_id) values (p_user, p_delta, p_reason, p_ref);
  return v_new;
end;
$$;

-- Grants an item. Returns true if it was new to the user.
create or replace function public._grant_item(p_user uuid, p_item text)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare v_new boolean;
begin
  insert into public.inventory (user_id, item_id) values (p_user, p_item)
  on conflict (user_id, item_id) do update set quantity = public.inventory.quantity + 1
  returning (xmax = 0) into v_new;
  return v_new;
end;
$$;

-- Grants a medal once (no duplicates). Returns true if newly earned.
create or replace function public._grant_medal(p_user uuid, p_medal text)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
begin
  if exists (select 1 from public.inventory where user_id = p_user and item_id = p_medal) then
    return false;
  end if;
  insert into public.inventory (user_id, item_id) values (p_user, p_medal) on conflict do nothing;
  return found;
end;
$$;

revoke execute on function public._add_coins(uuid, integer, text, text) from public, anon, authenticated;
revoke execute on function public._grant_item(uuid, text) from public, anon, authenticated;
revoke execute on function public._grant_medal(uuid, text) from public, anon, authenticated;

-- ---------------------------------------------------------------------------
-- New-user bootstrap
-- ---------------------------------------------------------------------------
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_role  text := coalesce(new.raw_user_meta_data ->> 'role', 'student');
  v_name  text := trim(coalesce(new.raw_user_meta_data ->> 'display_name', ''));
  v_code  text;
begin
  if v_role not in ('student','teacher') then
    v_role := 'student';
  end if;

  if v_role = 'teacher' then
    select value into v_code from public.app_config where key = 'teacher_signup_code';
    if v_code is not null and v_code <> ''
       and coalesce(new.raw_user_meta_data ->> 'teacher_code', '') <> v_code then
      raise exception 'Invalid teacher access code' using errcode = 'P0001';
    end if;
  end if;

  if v_name = '' then
    v_name := split_part(coalesce(new.email, 'Cesium user'), '@', 1);
  end if;
  v_name := left(v_name, 40);
  if public.has_blocked_word(v_name) then
    v_name := public.clean_text(v_name);
  end if;

  insert into public.profiles (id, role, display_name, coins)
  values (new.id, v_role, v_name, case when v_role = 'student' then 100 else 0 end);

  if v_role = 'student' then
    insert into public.coin_ledger (user_id, delta, reason) values (new.id, 100, 'welcome_bonus');
    perform public._grant_item(new.id, 'bg_lab');
    perform public._grant_item(new.id, 'head_cap');
  else
    perform public._grant_medal(new.id, 'medal_educator');
  end if;
  return new;
end;
$$;

create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();

-- Validate cosmetic profile edits: owned items, correct slots, clean names.
create or replace function public.profiles_before_update()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_slot text;
  v_col  text;
  v_item text;
begin
  new.updated_at := now();
  new.display_name := trim(new.display_name);
  if public.has_blocked_word(new.display_name) then
    raise exception 'That name contains a blocked word' using errcode = 'P0001';
  end if;
  if public.has_blocked_word(new.bio) then
    raise exception 'That bio contains a blocked word' using errcode = 'P0001';
  end if;

  -- Only validate equipment when changed by a client (auth.uid() is set).
  if (select auth.uid()) is not null then
    foreach v_col in array array['head','face','body','background','medal'] loop
      v_item := case v_col
        when 'head' then new.equipped_head
        when 'face' then new.equipped_face
        when 'body' then new.equipped_body
        when 'background' then new.equipped_background
        else new.equipped_medal end;
      if v_item is not null then
        select slot into v_slot from public.items where id = v_item;
        if v_slot is distinct from v_col then
          raise exception 'Item % cannot be equipped in the % slot', v_item, v_col using errcode = 'P0001';
        end if;
        if not exists (select 1 from public.inventory where user_id = new.id and item_id = v_item) then
          raise exception 'You do not own that item' using errcode = 'P0001';
        end if;
      end if;
    end loop;
  end if;
  return new;
end;
$$;

create trigger profiles_before_update
  before update on public.profiles
  for each row execute function public.profiles_before_update();

-- ---------------------------------------------------------------------------
-- Shop RPCs
-- ---------------------------------------------------------------------------
create or replace function public.rarity_refund(p_rarity text)
returns integer
language sql
immutable
as $$
  select case p_rarity
    when 'common' then 3 when 'uncommon' then 6 when 'rare' then 15
    when 'epic' then 35 when 'legendary' then 90 when 'mythic' then 250 else 0 end;
$$;

create or replace function public.purchase_pack(p_pack_id text)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid    uuid := (select auth.uid());
  v_pack   public.packs;
  v_coins  integer;
  v_total  numeric;
  v_roll   numeric;
  v_item   public.items;
  v_new    boolean;
  v_refund integer := 0;
begin
  if v_uid is null then raise exception 'Not signed in' using errcode = '28000'; end if;
  select * into v_pack from public.packs where id = p_pack_id;
  if not found then raise exception 'Pack not found' using errcode = 'P0002'; end if;

  select coins into v_coins from public.profiles where id = v_uid for update;
  if v_coins is null then raise exception 'Profile not found'; end if;
  if v_coins < v_pack.price then
    raise exception 'Not enough coins' using errcode = 'P0001';
  end if;

  perform public._add_coins(v_uid, -v_pack.price, 'pack', p_pack_id);

  select sum(weight) into v_total from public.pack_items where pack_id = p_pack_id;
  v_roll := random() * v_total;
  select i.* into v_item
    from (
      select pi.item_id, sum(pi.weight) over (order by pi.item_id) as cum
        from public.pack_items pi where pi.pack_id = p_pack_id
    ) c
    join public.items i on i.id = c.item_id
   where c.cum >= v_roll
   order by c.cum
   limit 1;

  v_new := public._grant_item(v_uid, v_item.id);
  if not v_new then
    v_refund := public.rarity_refund(v_item.rarity);
    perform public._add_coins(v_uid, v_refund, 'duplicate_refund', v_item.id);
  end if;

  if (select count(*) from public.inventory where user_id = v_uid and item_id not like 'medal_%') >= 10 then
    perform public._grant_medal(v_uid, 'medal_collector');
  end if;
  if (select coins_spent from public.profiles where id = v_uid) >= 1000 then
    perform public._grant_medal(v_uid, 'medal_big_spender');
  end if;

  return jsonb_build_object(
    'item_id', v_item.id, 'name', v_item.name, 'rarity', v_item.rarity, 'slot', v_item.slot,
    'is_new', v_new, 'refund', v_refund,
    'coins', (select coins from public.profiles where id = v_uid));
end;
$$;

create or replace function public.purchase_item(p_item_id text)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid   uuid := (select auth.uid());
  v_item  public.items;
  v_coins integer;
begin
  if v_uid is null then raise exception 'Not signed in' using errcode = '28000'; end if;
  select * into v_item from public.items where id = p_item_id;
  if not found or v_item.price is null or v_item.slot = 'medal' then
    raise exception 'That item is not for sale' using errcode = 'P0001';
  end if;
  if exists (select 1 from public.inventory where user_id = v_uid and item_id = p_item_id) then
    raise exception 'You already own that item' using errcode = 'P0001';
  end if;
  select coins into v_coins from public.profiles where id = v_uid for update;
  if v_coins < v_item.price then
    raise exception 'Not enough coins' using errcode = 'P0001';
  end if;
  perform public._add_coins(v_uid, -v_item.price, 'item', p_item_id);
  perform public._grant_item(v_uid, p_item_id);
  if (select coins_spent from public.profiles where id = v_uid) >= 1000 then
    perform public._grant_medal(v_uid, 'medal_big_spender');
  end if;
  return jsonb_build_object('item_id', v_item.id, 'coins', (select coins from public.profiles where id = v_uid));
end;
$$;

-- Daily reward: 25 coins + 5 per streak day (max +50). Uses UTC days.
create or replace function public.claim_daily_reward()
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid    uuid := (select auth.uid());
  v_prof   public.profiles;
  v_today  date := (now() at time zone 'utc')::date;
  v_streak integer;
  v_amount integer;
begin
  if v_uid is null then raise exception 'Not signed in' using errcode = '28000'; end if;
  select * into v_prof from public.profiles where id = v_uid for update;
  if v_prof.role <> 'student' then
    raise exception 'Only students earn coins' using errcode = 'P0001';
  end if;
  if v_prof.last_daily_claim = v_today then
    raise exception 'Already claimed today' using errcode = 'P0001';
  end if;
  v_streak := case when v_prof.last_daily_claim = v_today - 1 then v_prof.daily_streak + 1 else 1 end;
  v_amount := 25 + least(v_streak - 1, 10) * 5;
  update public.profiles set last_daily_claim = v_today, daily_streak = v_streak where id = v_uid;
  perform public._add_coins(v_uid, v_amount, 'daily_reward', v_today::text);
  if v_streak >= 7 then
    perform public._grant_medal(v_uid, 'medal_streak');
  end if;
  return jsonb_build_object('amount', v_amount, 'streak', v_streak,
    'coins', (select coins from public.profiles where id = v_uid));
end;
$$;

-- ===================== 20261011000200_classes.sql =====================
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

-- ===================== 20261011000300_learning.sql =====================
-- ============================================================================
-- Cesium — question sets, assignments, attempts, grades, teams, live sessions
-- ============================================================================

-- ---------------------------------------------------------------------------
-- Question sets
-- ---------------------------------------------------------------------------
create table public.question_sets (
  id             uuid primary key default gen_random_uuid(),
  owner_id       uuid not null references public.profiles(id) on delete cascade,
  title          text not null check (char_length(trim(title)) between 1 and 80),
  description    text not null default '' check (char_length(description) <= 500),
  subject        text not null default '' check (char_length(subject) <= 40),
  color          text not null default '#6440c8' check (color ~ '^#[0-9a-fA-F]{6}$'),
  is_public      boolean not null default false,
  question_count integer not null default 0,
  source_set_id  uuid references public.question_sets(id) on delete set null,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now()
);
create index question_sets_owner_idx on public.question_sets (owner_id);
create index question_sets_public_idx on public.question_sets (is_public) where is_public;
alter table public.question_sets enable row level security;
create trigger question_sets_touch before update on public.question_sets
  for each row execute function public.touch_updated_at();

create table public.questions (
  id          uuid primary key default gen_random_uuid(),
  set_id      uuid not null references public.question_sets(id) on delete cascade,
  position    integer not null default 0,
  kind        text not null check (kind in ('mc','tf','typed')),
  prompt      text not null check (char_length(trim(prompt)) between 1 and 500),
  image_url   text check (image_url is null or char_length(image_url) <= 1000),
  choices     text[] not null default '{}',
  time_limit  integer not null default 20 check (time_limit between 5 and 300),
  created_at  timestamptz not null default now(),
  check (
    (kind = 'mc' and array_length(choices, 1) between 2 and 6) or
    (kind = 'tf' and choices = array['True','False']) or
    (kind = 'typed' and coalesce(array_length(choices, 1), 0) = 0)
  )
);
create index questions_set_idx on public.questions (set_id, position);
alter table public.questions enable row level security;

-- Answer keys live in their own table so students can never select them.
create table public.question_keys (
  question_id      uuid primary key references public.questions(id) on delete cascade,
  set_id           uuid not null references public.question_sets(id) on delete cascade,
  correct_choices  integer[] not null default '{}',
  accepted_answers text[] not null default '{}',
  explanation      text not null default '' check (char_length(explanation) <= 500)
);
create index question_keys_set_idx on public.question_keys (set_id);
alter table public.question_keys enable row level security;

create or replace function public.question_keys_validate()
returns trigger language plpgsql security definer set search_path = '' as $$
declare v_q public.questions;
begin
  select * into v_q from public.questions where id = new.question_id;
  if not found then raise exception 'Question not found'; end if;
  new.set_id := v_q.set_id;
  if v_q.kind in ('mc','tf') then
    if coalesce(array_length(new.correct_choices, 1), 0) = 0 then
      raise exception 'Pick at least one correct answer' using errcode = 'P0001';
    end if;
    if exists (select 1 from unnest(new.correct_choices) c where c < 0 or c >= array_length(v_q.choices, 1)) then
      raise exception 'Correct answer index out of range' using errcode = 'P0001';
    end if;
    new.accepted_answers := '{}';
  else
    new.accepted_answers := coalesce(
      (select array_agg(distinct trim(a)) from unnest(new.accepted_answers) a where trim(a) <> ''), '{}');
    if coalesce(array_length(new.accepted_answers, 1), 0) = 0 then
      raise exception 'Typed questions need at least one accepted answer' using errcode = 'P0001';
    end if;
    new.correct_choices := '{}';
  end if;
  return new;
end;
$$;
create trigger question_keys_validate before insert or update on public.question_keys
  for each row execute function public.question_keys_validate();

create or replace function public.refresh_set_question_count()
returns trigger language plpgsql security definer set search_path = '' as $$
declare v_set uuid := coalesce(new.set_id, old.set_id);
begin
  update public.question_sets
     set question_count = (select count(*) from public.questions where set_id = v_set),
         updated_at = now()
   where id = v_set;
  return null;
end;
$$;
create trigger questions_count after insert or delete on public.questions
  for each row execute function public.refresh_set_question_count();

-- ---------------------------------------------------------------------------
-- Assignments (classwork). Every assignment is a game.
-- ---------------------------------------------------------------------------
create table public.assignments (
  id              uuid primary key default gen_random_uuid(),
  class_id        uuid not null references public.classes(id) on delete cascade,
  created_by      uuid not null references public.profiles(id) on delete cascade,
  set_id          uuid references public.question_sets(id) on delete restrict,
  title           text not null check (char_length(trim(title)) between 1 and 100),
  instructions    text not null default '' check (char_length(instructions) <= 2000),
  play_type       text not null check (play_type in ('solo','team','live')),
  mode            text not null check (char_length(mode) between 1 and 32),
  category_id     uuid references public.grade_categories(id) on delete set null,
  points_possible numeric(7,2) not null default 100 check (points_possible >= 0 and points_possible <= 10000),
  is_graded       boolean not null default true,
  open_at         timestamptz,
  due_at          timestamptz,
  max_attempts    integer check (max_attempts is null or max_attempts between 1 and 100),
  settings        jsonb not null default '{}'::jsonb,
  status          text not null default 'published' check (status in ('draft','published')),
  live_session_id uuid,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  check (due_at is null or open_at is null or due_at > open_at)
);
create index assignments_class_idx on public.assignments (class_id, due_at);
create index assignments_set_idx on public.assignments (set_id);
alter table public.assignments enable row level security;
create trigger assignments_touch before update on public.assignments
  for each row execute function public.touch_updated_at();

create or replace function public.is_assignment_open(a public.assignments)
returns boolean language sql stable as $$
  select a.status = 'published' and (a.open_at is null or a.open_at <= now());
$$;

-- Can the current user read questions of this set?
create or replace function public.can_view_set(p_set uuid)
returns boolean language sql stable security definer set search_path = '' as $$
  select exists (
      select 1 from public.question_sets s
       where s.id = p_set
         and (s.owner_id = (select auth.uid()) or (s.is_public and public.is_teacher()))
    )
    or exists (
      select 1 from public.assignments a
        join public.class_members m on m.class_id = a.class_id and m.user_id = (select auth.uid())
       where a.set_id = p_set and a.status = 'published' and a.play_type in ('solo','team')
         and (a.open_at is null or a.open_at <= now())
    )
    or exists (
      select 1 from public.assignments a
        join public.classes c on c.id = a.class_id and c.teacher_id = (select auth.uid())
       where a.set_id = p_set
    );
$$;

create or replace function public.owns_set(p_set uuid)
returns boolean language sql stable security definer set search_path = '' as $$
  select exists (select 1 from public.question_sets where id = p_set and owner_id = (select auth.uid()));
$$;

create or replace function public.can_view_set_keys(p_set uuid)
returns boolean language sql stable security definer set search_path = '' as $$
  select exists (
    select 1 from public.question_sets s
     where s.id = p_set
       and (s.owner_id = (select auth.uid()) or (s.is_public and public.is_teacher()))
  );
$$;

create policy "sets: read" on public.question_sets
  for select to authenticated using (
    owner_id = (select auth.uid()) or (is_public and public.is_teacher()) or public.can_view_set(id));
create policy "sets: teacher inserts own" on public.question_sets
  for insert to authenticated with check (owner_id = (select auth.uid()) and public.is_teacher());
create policy "sets: owner updates" on public.question_sets
  for update to authenticated using (owner_id = (select auth.uid())) with check (owner_id = (select auth.uid()));
create policy "sets: owner deletes" on public.question_sets
  for delete to authenticated using (owner_id = (select auth.uid()));
revoke update on public.question_sets from anon, authenticated;
grant update (title, description, subject, color, is_public) on public.question_sets to authenticated;

create policy "questions: read" on public.questions
  for select to authenticated using (public.can_view_set(set_id));
create policy "questions: owner writes" on public.questions
  for all to authenticated using (public.owns_set(set_id)) with check (public.owns_set(set_id));

create policy "keys: owner or teacher for public sets" on public.question_keys
  for select to authenticated using (public.can_view_set_keys(set_id));
create policy "keys: owner writes" on public.question_keys
  for all to authenticated using (public.owns_set(set_id)) with check (public.owns_set(set_id));

create policy "assignments: class reads" on public.assignments
  for select to authenticated using (
    public.is_class_teacher(class_id) or (status = 'published' and public.is_class_student(class_id)));
create policy "assignments: teacher inserts" on public.assignments
  for insert to authenticated with check (
    public.is_class_teacher(class_id) and created_by = (select auth.uid())
    and (set_id is null or public.owns_set(set_id)));
create policy "assignments: teacher updates" on public.assignments
  for update to authenticated
  using (public.is_class_teacher(class_id))
  with check (public.is_class_teacher(class_id) and (set_id is null or public.owns_set(set_id)));
create policy "assignments: teacher deletes" on public.assignments
  for delete to authenticated using (public.is_class_teacher(class_id));

-- Copy any readable set into the caller's library (used before assigning someone else's public set)
create or replace function public.copy_set(p_set uuid)
returns public.question_sets
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_src public.question_sets;
  v_new public.question_sets;
  v_q   record;
  v_qid uuid;
begin
  if not public.is_teacher() then raise exception 'Only teachers can copy sets' using errcode = '42501'; end if;
  select * into v_src from public.question_sets where id = p_set;
  if not found or not public.can_view_set_keys(p_set) then
    raise exception 'Set not found' using errcode = 'P0002';
  end if;
  insert into public.question_sets (owner_id, title, description, subject, color, is_public, source_set_id)
  values ((select auth.uid()), left(v_src.title, 80), v_src.description, v_src.subject, v_src.color, false, v_src.id)
  returning * into v_new;
  for v_q in
    select q.*, k.correct_choices, k.accepted_answers, k.explanation
      from public.questions q left join public.question_keys k on k.question_id = q.id
     where q.set_id = p_set order by q.position
  loop
    insert into public.questions (set_id, position, kind, prompt, image_url, choices, time_limit)
    values (v_new.id, v_q.position, v_q.kind, v_q.prompt, v_q.image_url, v_q.choices, v_q.time_limit)
    returning id into v_qid;
    insert into public.question_keys (question_id, set_id, correct_choices, accepted_answers, explanation)
    values (v_qid, v_new.id, coalesce(v_q.correct_choices, '{}'), coalesce(v_q.accepted_answers, '{}'), coalesce(v_q.explanation, ''));
  end loop;
  select * into v_new from public.question_sets where id = v_new.id;
  return v_new;
end;
$$;

-- Atomically replace all questions in a set (used by the set builder's Save).
-- p_questions: [{kind, prompt, image_url, choices[], time_limit, correct_choices[], accepted_answers[], explanation}]
create or replace function public.save_set_questions(p_set uuid, p_questions jsonb)
returns integer
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_q   jsonb;
  v_pos integer := 0;
  v_qid uuid;
begin
  if not public.owns_set(p_set) then raise exception 'Not your set' using errcode = '42501'; end if;
  if jsonb_typeof(p_questions) <> 'array' then raise exception 'Questions must be an array'; end if;
  if jsonb_array_length(p_questions) > 300 then
    raise exception 'A set can have at most 300 questions' using errcode = 'P0001';
  end if;
  delete from public.questions where set_id = p_set;
  for v_q in select * from jsonb_array_elements(p_questions) loop
    insert into public.questions (set_id, position, kind, prompt, image_url, choices, time_limit)
    values (
      p_set, v_pos, v_q->>'kind', trim(v_q->>'prompt'), nullif(trim(coalesce(v_q->>'image_url','')), ''),
      coalesce((select array_agg(trim(x)) from jsonb_array_elements_text(coalesce(v_q->'choices','[]'::jsonb)) x), '{}'),
      coalesce((v_q->>'time_limit')::int, 20))
    returning id into v_qid;
    insert into public.question_keys (question_id, set_id, correct_choices, accepted_answers, explanation)
    values (
      v_qid, p_set,
      coalesce((select array_agg(x::int) from jsonb_array_elements_text(coalesce(v_q->'correct_choices','[]'::jsonb)) x), '{}'),
      coalesce((select array_agg(x) from jsonb_array_elements_text(coalesce(v_q->'accepted_answers','[]'::jsonb)) x), '{}'),
      left(coalesce(v_q->>'explanation', ''), 500));
    v_pos := v_pos + 1;
  end loop;
  update public.question_sets set updated_at = now() where id = p_set;
  return v_pos;
end;
$$;

-- ---------------------------------------------------------------------------
-- Teams (Team Play)
-- ---------------------------------------------------------------------------
create table public.teams (
  id            uuid primary key default gen_random_uuid(),
  assignment_id uuid not null references public.assignments(id) on delete cascade,
  name          text not null,
  color         text not null,
  position      integer not null default 0,
  score         bigint not null default 0
);
create index teams_assignment_idx on public.teams (assignment_id);
alter table public.teams enable row level security;

create table public.team_members (
  assignment_id uuid not null references public.assignments(id) on delete cascade,
  team_id       uuid not null references public.teams(id) on delete cascade,
  user_id       uuid not null references public.profiles(id) on delete cascade,
  primary key (assignment_id, user_id)
);
create index team_members_team_idx on public.team_members (team_id);
alter table public.team_members enable row level security;

create table public.team_tiles (
  assignment_id uuid not null references public.assignments(id) on delete cascade,
  tile          integer not null check (tile >= 0 and tile < 400),
  team_id       uuid not null references public.teams(id) on delete cascade,
  claimed_by    uuid references public.profiles(id) on delete set null,
  claimed_at    timestamptz not null default now(),
  primary key (assignment_id, tile)
);
alter table public.team_tiles enable row level security;

create table public.team_events (
  id             bigint generated always as identity primary key,
  assignment_id  uuid not null references public.assignments(id) on delete cascade,
  team_id        uuid not null references public.teams(id) on delete cascade,
  user_id        uuid references public.profiles(id) on delete set null,
  kind           text not null,
  amount         bigint not null default 0,
  target_team_id uuid references public.teams(id) on delete set null,
  created_at     timestamptz not null default now()
);
create index team_events_assignment_idx on public.team_events (assignment_id, created_at desc);
alter table public.team_events enable row level security;

create or replace function public.can_access_assignment(p_assignment uuid)
returns boolean language sql stable security definer set search_path = '' as $$
  select exists (select 1 from public.assignments a where a.id = p_assignment and public.can_access_class(a.class_id));
$$;

create policy "teams: class reads" on public.teams for select to authenticated
  using (public.can_access_assignment(assignment_id));
create policy "team_members: class reads" on public.team_members for select to authenticated
  using (public.can_access_assignment(assignment_id));
create policy "team_tiles: class reads" on public.team_tiles for select to authenticated
  using (public.can_access_assignment(assignment_id));
create policy "team_events: class reads" on public.team_events for select to authenticated
  using (public.can_access_assignment(assignment_id));
revoke insert, update, delete on public.teams, public.team_members, public.team_tiles, public.team_events
  from anon, authenticated;

-- Creates balanced teams the first time, and places any not-yet-placed students on the smallest team.
create or replace function public._ensure_teams(p_assignment uuid)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_a       public.assignments;
  v_count   integer;
  v_members integer;
  v_names   constant text[] := array['Proton','Neutron','Electron','Photon','Quark','Gluon','Muon','Boson'];
  v_colors  constant text[] := array['#7b4dff','#e0457b','#21a89a','#f08a24','#3b7dd8','#c8404f','#4c9a2a','#b8860b'];
  v_user    uuid;
  v_team    uuid;
  i         integer;
begin
  select * into v_a from public.assignments where id = p_assignment for update;
  if not found or v_a.play_type <> 'team' then return; end if;

  if not exists (select 1 from public.teams where assignment_id = p_assignment) then
    select count(*) into v_members from public.class_members where class_id = v_a.class_id;
    v_count := coalesce(nullif(v_a.settings->>'team_count', '')::int, 0);
    if v_count <= 0 then
      v_count := greatest(2, least(8, ceil(v_members / 4.0)::int));
    end if;
    v_count := greatest(2, least(8, v_count));
    for i in 1..v_count loop
      insert into public.teams (assignment_id, name, color, position)
      values (p_assignment, 'Team ' || v_names[i], v_colors[i], i - 1);
    end loop;
  end if;

  -- Place every unplaced student (random order) on the currently smallest team.
  for v_user in
    select m.user_id from public.class_members m
     where m.class_id = v_a.class_id
       and not exists (select 1 from public.team_members tm where tm.assignment_id = p_assignment and tm.user_id = m.user_id)
     order by random()
  loop
    select t.id into v_team
      from public.teams t
      left join public.team_members tm on tm.team_id = t.id
     where t.assignment_id = p_assignment
     group by t.id, t.position
     order by count(tm.user_id), random()
     limit 1;
    insert into public.team_members (assignment_id, team_id, user_id) values (p_assignment, v_team, v_user);
  end loop;
end;
$$;
revoke execute on function public._ensure_teams(uuid) from public, anon, authenticated;

-- ---------------------------------------------------------------------------
-- Attempts (solo & team play) and answers
-- ---------------------------------------------------------------------------
create table public.attempts (
  id             uuid primary key default gen_random_uuid(),
  assignment_id  uuid not null references public.assignments(id) on delete cascade,
  user_id        uuid not null references public.profiles(id) on delete cascade,
  team_id        uuid references public.teams(id) on delete set null,
  status         text not null default 'in_progress' check (status in ('in_progress','submitted')),
  question_order uuid[] not null default '{}',
  answered_count integer not null default 0,   -- distinct questions answered
  correct_count  integer not null default 0,   -- distinct questions correct on first try
  total_answers  integer not null default 0,
  total_correct  integer not null default 0,
  credits        integer not null default 0,   -- team-mode action credits
  game_score     bigint not null default 0,
  percent        numeric(5,2),
  coins_awarded  integer not null default 0,
  is_late        boolean not null default false,
  last_answer_at timestamptz,
  started_at     timestamptz not null default now(),
  submitted_at   timestamptz
);
create index attempts_assignment_idx on public.attempts (assignment_id, user_id);
create index attempts_user_idx on public.attempts (user_id, started_at desc);
create unique index attempts_one_open_idx on public.attempts (assignment_id, user_id) where status = 'in_progress';
alter table public.attempts enable row level security;

create table public.attempt_answers (
  id          bigint generated always as identity primary key,
  attempt_id  uuid not null references public.attempts(id) on delete cascade,
  question_id uuid not null references public.questions(id) on delete cascade,
  response    jsonb not null,
  is_correct  boolean not null,
  is_first    boolean not null,
  answered_at timestamptz not null default now()
);
create index attempt_answers_attempt_idx on public.attempt_answers (attempt_id, question_id);
alter table public.attempt_answers enable row level security;

create policy "attempts: own or class teacher" on public.attempts for select to authenticated
  using (user_id = (select auth.uid()) or exists (
    select 1 from public.assignments a where a.id = assignment_id and public.is_class_teacher(a.class_id)));
create policy "attempt_answers: own or class teacher" on public.attempt_answers for select to authenticated
  using (exists (
    select 1 from public.attempts t join public.assignments a on a.id = t.assignment_id
     where t.id = attempt_id and (t.user_id = (select auth.uid()) or public.is_class_teacher(a.class_id))));
revoke insert, update, delete on public.attempts, public.attempt_answers from anon, authenticated;

-- ---------------------------------------------------------------------------
-- Grades (Skyward-style gradebook cells)
-- ---------------------------------------------------------------------------
create table public.grades (
  assignment_id uuid not null references public.assignments(id) on delete cascade,
  student_id    uuid not null references public.profiles(id) on delete cascade,
  points        numeric(7,2) check (points is null or (points >= 0 and points <= 100000)),
  status        text check (status in ('missing','late','excused','incomplete')),
  is_override   boolean not null default false,
  comment       text not null default '' check (char_length(comment) <= 500),
  updated_by    uuid references public.profiles(id) on delete set null,
  updated_at    timestamptz not null default now(),
  primary key (assignment_id, student_id)
);
create index grades_student_idx on public.grades (student_id);
alter table public.grades enable row level security;

create policy "grades: student reads own, teacher reads class" on public.grades for select to authenticated
  using (student_id = (select auth.uid()) or exists (
    select 1 from public.assignments a where a.id = assignment_id and public.is_class_teacher(a.class_id)));
create policy "grades: teacher inserts" on public.grades for insert to authenticated
  with check (exists (select 1 from public.assignments a where a.id = assignment_id and public.is_class_teacher(a.class_id))
              and exists (select 1 from public.assignments a join public.class_members m on m.class_id = a.class_id
                           where a.id = assignment_id and m.user_id = student_id));
create policy "grades: teacher updates" on public.grades for update to authenticated
  using (exists (select 1 from public.assignments a where a.id = assignment_id and public.is_class_teacher(a.class_id)))
  with check (exists (select 1 from public.assignments a where a.id = assignment_id and public.is_class_teacher(a.class_id)));
create policy "grades: teacher deletes" on public.grades for delete to authenticated
  using (exists (select 1 from public.assignments a where a.id = assignment_id and public.is_class_teacher(a.class_id)));

create or replace function public.grades_stamp()
returns trigger language plpgsql security definer set search_path = '' as $$
begin
  new.updated_at := now();
  if (select auth.uid()) is not null then
    new.updated_by := (select auth.uid());
  end if;
  return new;
end;
$$;
create trigger grades_stamp before insert or update on public.grades
  for each row execute function public.grades_stamp();

-- ---------------------------------------------------------------------------
-- Live sessions (host-run realtime games)
-- ---------------------------------------------------------------------------
create table public.live_sessions (
  id            uuid primary key default gen_random_uuid(),
  class_id      uuid not null references public.classes(id) on delete cascade,
  host_id       uuid not null references public.profiles(id) on delete cascade,
  set_id        uuid references public.question_sets(id) on delete set null,
  assignment_id uuid references public.assignments(id) on delete set null,
  mode          text not null check (char_length(mode) between 1 and 32),
  title         text not null check (char_length(trim(title)) between 1 and 100),
  status        text not null default 'lobby' check (status in ('scheduled','lobby','running','ended','cancelled')),
  settings      jsonb not null default '{}'::jsonb,
  scheduled_for timestamptz,
  started_at    timestamptz,
  ended_at      timestamptz,
  created_at    timestamptz not null default now()
);
create index live_sessions_class_idx on public.live_sessions (class_id, status);
create unique index live_sessions_one_active_idx on public.live_sessions (class_id) where status in ('lobby','running');
alter table public.live_sessions enable row level security;

alter table public.assignments
  add constraint assignments_live_session_fk foreign key (live_session_id)
  references public.live_sessions(id) on delete set null;

create table public.live_results (
  session_id    uuid not null references public.live_sessions(id) on delete cascade,
  user_id       uuid not null references public.profiles(id) on delete cascade,
  rank          integer not null,
  score         bigint not null default 0,
  correct       integer not null default 0,
  answered      integer not null default 0,
  team          text,
  coins_awarded integer not null default 0,
  primary key (session_id, user_id)
);
alter table public.live_results enable row level security;

create policy "live_sessions: class reads" on public.live_sessions for select to authenticated
  using (public.can_access_class(class_id));
create policy "live_sessions: host updates" on public.live_sessions for update to authenticated
  using (host_id = (select auth.uid())) with check (host_id = (select auth.uid()));
create policy "live_sessions: host deletes unstarted" on public.live_sessions for delete to authenticated
  using (host_id = (select auth.uid()) and status in ('scheduled','cancelled'));
revoke insert, update on public.live_sessions from anon, authenticated;
grant update (status, title, settings, scheduled_for) on public.live_sessions to authenticated;

create policy "live_results: class reads" on public.live_results for select to authenticated
  using (exists (select 1 from public.live_sessions s where s.id = session_id and public.can_access_class(s.class_id)));
revoke insert, update, delete on public.live_results from anon, authenticated;

-- Enforce legal status transitions and stamp timestamps.
create or replace function public.live_sessions_transition()
returns trigger language plpgsql security definer set search_path = '' as $$
begin
  if new.status is distinct from old.status then
    if not (
      (old.status = 'scheduled' and new.status in ('lobby','cancelled')) or
      (old.status = 'lobby'     and new.status in ('running','cancelled')) or
      (old.status = 'running'   and new.status in ('ended','cancelled'))
    ) then
      raise exception 'Cannot move a live game from % to %', old.status, new.status using errcode = 'P0001';
    end if;
    if new.status = 'running' then new.started_at := now(); end if;
    if new.status in ('ended','cancelled') then new.ended_at := now(); end if;
  end if;
  if old.status in ('ended','cancelled') then
    raise exception 'This live game is over' using errcode = 'P0001';
  end if;
  return new;
end;
$$;
create trigger live_sessions_transition before update on public.live_sessions
  for each row execute function public.live_sessions_transition();

-- ===================== 20261011000400_social.sql =====================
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

-- ===================== 20261011000500_gameplay.sql =====================
-- ============================================================================
-- Cesium — gameplay RPCs: attempts, answer checking, team actions, live games
-- ============================================================================

revoke update on public.assignments from anon, authenticated;
grant update (title, instructions, category_id, points_possible, is_graded, open_at, due_at,
              max_attempts, settings, status, set_id) on public.assignments to authenticated;

create or replace function public.valid_mode(p_play_type text, p_mode text)
returns boolean language sql immutable as $$
  select case p_play_type
    when 'solo' then p_mode in ('classic','vault','nitro','tycoon','speedrun')
    when 'team' then p_mode in ('classic','nitro_relay','territory','team_vault')
    when 'live' then p_mode in ('stock_rush','head2head','vault','nitro','tug_of_war','tycoon','territory')
    else false end;
$$;

create or replace function public.assignments_before_write()
returns trigger language plpgsql security definer set search_path = '' as $$
begin
  new.title := trim(new.title);
  if not public.valid_mode(new.play_type, new.mode) then
    raise exception 'Mode % is not available for % play', new.mode, new.play_type using errcode = 'P0001';
  end if;
  if new.category_id is not null and not exists (
       select 1 from public.grade_categories where id = new.category_id and class_id = new.class_id) then
    raise exception 'Category does not belong to this class' using errcode = 'P0001';
  end if;
  if new.play_type in ('solo','team') and new.status = 'published' then
    if new.set_id is null then
      raise exception 'Pick a question set first' using errcode = 'P0001';
    end if;
    if (select question_count from public.question_sets where id = new.set_id) < 1 then
      raise exception 'That set has no questions yet' using errcode = 'P0001';
    end if;
  end if;
  if tg_op = 'UPDATE' and new.set_id is distinct from old.set_id
     and exists (select 1 from public.attempts where assignment_id = new.id) then
    raise exception 'Students have already started this assignment; its set can''t be changed' using errcode = 'P0001';
  end if;
  if new.settings is null or jsonb_typeof(new.settings) <> 'object' then
    new.settings := '{}'::jsonb;
  end if;
  return new;
end;
$$;
create trigger assignments_before_write before insert or update on public.assignments
  for each row execute function public.assignments_before_write();

create or replace function public.assignments_after_write()
returns trigger language plpgsql security definer set search_path = '' as $$
declare v_name text;
begin
  if new.status = 'published' and (tg_op = 'INSERT' or old.status <> 'published') and new.play_type in ('solo','team') then
    select display_name into v_name from public.profiles where id = new.created_by;
    insert into public.stream_posts (class_id, author_id, kind, body, assignment_id)
    values (new.class_id, new.created_by, 'assignment',
            coalesce(v_name, 'Your teacher') || ' added a new assignment called "' || new.title || '"', new.id);
    if new.play_type = 'team' then
      perform public._ensure_teams(new.id);
    end if;
  end if;
  return null;
end;
$$;
create trigger assignments_after_write after insert or update on public.assignments
  for each row execute function public.assignments_after_write();

-- ---------------------------------------------------------------------------
-- Answer checking
-- ---------------------------------------------------------------------------
create or replace function public.normalize_answer(p text)
returns text language sql immutable as $$
  select regexp_replace(regexp_replace(lower(trim(coalesce(p, ''))), '\s+', ' ', 'g'), '^[[:punct:] ]+|[[:punct:] ]+$', '', 'g');
$$;

-- Returns (is_correct, key). p_response: {"choice": int} for mc/tf, {"text": str} for typed.
create or replace function public._check_answer(p_question uuid, p_response jsonb)
returns table (is_correct boolean, correct_choices integer[], accepted_answers text[], explanation text)
language plpgsql stable security definer set search_path = '' as $$
declare
  v_q public.questions;
  v_k public.question_keys;
  v_choice integer;
begin
  select * into v_q from public.questions where id = p_question;
  select * into v_k from public.question_keys where question_id = p_question;
  if v_q.id is null or v_k.question_id is null then
    raise exception 'Question not found' using errcode = 'P0002';
  end if;
  if v_q.kind in ('mc','tf') then
    begin
      v_choice := (p_response->>'choice')::int;
    exception when others then
      v_choice := null;
    end;
    is_correct := v_choice is not null and v_choice = any(v_k.correct_choices);
  else
    is_correct := exists (
      select 1 from unnest(v_k.accepted_answers) a
       where public.normalize_answer(a) = public.normalize_answer(p_response->>'text')
         and public.normalize_answer(a) <> '');
  end if;
  correct_choices := v_k.correct_choices;
  accepted_answers := v_k.accepted_answers;
  explanation := v_k.explanation;
  return next;
end;
$$;
revoke execute on function public._check_answer(uuid, jsonb) from public, anon, authenticated;

-- ---------------------------------------------------------------------------
-- Attempts
-- ---------------------------------------------------------------------------
create or replace function public.start_attempt(p_assignment uuid)
returns public.attempts
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid     uuid := (select auth.uid());
  v_a       public.assignments;
  v_attempt public.attempts;
  v_limit   integer;
  v_order   uuid[];
  v_team    uuid;
begin
  if v_uid is null then raise exception 'Not signed in' using errcode = '28000'; end if;
  select * into v_a from public.assignments where id = p_assignment;
  if not found or v_a.status <> 'published' or v_a.play_type not in ('solo','team') then
    raise exception 'Assignment not found' using errcode = 'P0002';
  end if;
  if not exists (select 1 from public.class_members where class_id = v_a.class_id and user_id = v_uid) then
    raise exception 'You are not in this class' using errcode = '42501';
  end if;
  if v_a.open_at is not null and v_a.open_at > now() then
    raise exception 'This assignment is not open yet' using errcode = 'P0001';
  end if;

  select * into v_attempt from public.attempts
   where assignment_id = p_assignment and user_id = v_uid and status = 'in_progress';
  if found then
    return v_attempt;
  end if;

  if v_a.due_at is not null and v_a.due_at < now()
     and coalesce((v_a.settings->>'allow_late')::boolean, true) = false then
    raise exception 'This assignment is closed' using errcode = 'P0001';
  end if;
  if v_a.max_attempts is not null and (
       select count(*) from public.attempts
        where assignment_id = p_assignment and user_id = v_uid and status = 'submitted') >= v_a.max_attempts then
    raise exception 'No attempts left' using errcode = 'P0001';
  end if;

  v_limit := nullif(v_a.settings->>'question_limit', '')::int;
  select array_agg(id) into v_order from (
    select q.id from public.questions q
     where q.set_id = v_a.set_id
     order by case when coalesce((v_a.settings->>'shuffle')::boolean, true) then random() else q.position end
     limit coalesce(v_limit, 1000)
  ) s;
  if v_order is null then
    raise exception 'This assignment has no questions' using errcode = 'P0001';
  end if;

  if v_a.play_type = 'team' then
    perform public._ensure_teams(p_assignment);
    select team_id into v_team from public.team_members where assignment_id = p_assignment and user_id = v_uid;
  end if;

  insert into public.attempts (assignment_id, user_id, team_id, question_order)
  values (p_assignment, v_uid, v_team, v_order)
  returning * into v_attempt;
  return v_attempt;
end;
$$;

create or replace function public.answer_question(p_attempt uuid, p_question uuid, p_response jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid     uuid := (select auth.uid());
  v_t       public.attempts;
  v_a       public.assignments;
  v_check   record;
  v_first   boolean;
  v_reveal  boolean;
  v_gain    bigint := 0;
  v_score   bigint;
begin
  if v_uid is null then raise exception 'Not signed in' using errcode = '28000'; end if;
  select * into v_t from public.attempts where id = p_attempt for update;
  if not found or v_t.user_id <> v_uid then raise exception 'Attempt not found' using errcode = 'P0002'; end if;
  if v_t.status <> 'in_progress' then raise exception 'This attempt is already submitted' using errcode = 'P0001'; end if;
  if not (p_question = any(v_t.question_order)) then
    raise exception 'That question is not part of this attempt' using errcode = 'P0001';
  end if;
  if v_t.last_answer_at is not null and v_t.last_answer_at > now() - interval '300 milliseconds' then
    raise exception 'Too fast' using errcode = 'P0001';
  end if;
  select * into v_a from public.assignments where id = v_t.assignment_id;

  select * into v_check from public._check_answer(p_question, coalesce(p_response, '{}'::jsonb));
  v_first := not exists (select 1 from public.attempt_answers where attempt_id = p_attempt and question_id = p_question);

  insert into public.attempt_answers (attempt_id, question_id, response, is_correct, is_first)
  values (p_attempt, p_question, coalesce(p_response, '{}'::jsonb), v_check.is_correct, v_first);

  update public.attempts set
    total_answers  = total_answers + 1,
    total_correct  = total_correct + (v_check.is_correct)::int,
    answered_count = answered_count + (v_first)::int,
    correct_count  = correct_count + (v_first and v_check.is_correct)::int,
    credits        = credits + case when v_check.is_correct and v_a.play_type = 'team' and v_a.mode in ('territory','team_vault') then 1 else 0 end,
    last_answer_at = now()
  where id = p_attempt
  returning * into v_t;

  -- Team scoring for score-based team modes
  if v_check.is_correct and v_a.play_type = 'team' and v_t.team_id is not null and v_a.mode in ('classic','nitro_relay') then
    v_gain := case v_a.mode when 'classic' then 100 else 10 end;
    update public.teams set score = score + v_gain where id = v_t.team_id returning score into v_score;
    insert into public.team_events (assignment_id, team_id, user_id, kind, amount)
    values (v_a.id, v_t.team_id, v_uid, 'answer', v_gain);
  end if;

  v_reveal := coalesce((v_a.settings->>'show_answers')::boolean, true);
  return jsonb_build_object(
    'correct', v_check.is_correct,
    'first', v_first,
    'correct_choices', case when v_reveal then to_jsonb(v_check.correct_choices) else null end,
    'accepted_answers', case when v_reveal then to_jsonb(v_check.accepted_answers) else null end,
    'explanation', case when v_reveal then v_check.explanation else null end,
    'answered_count', v_t.answered_count,
    'correct_count', v_t.correct_count,
    'credits', v_t.credits,
    'team_gain', v_gain);
end;
$$;

-- Writes the gradebook cell from the best submitted attempt (unless the teacher overrode it).
create or replace function public._sync_grade(p_assignment uuid, p_user uuid)
returns numeric
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_a     public.assignments;
  v_best  numeric;
  v_late  boolean;
  v_pts   numeric;
begin
  select * into v_a from public.assignments where id = p_assignment;
  if not v_a.is_graded then return null; end if;
  select percent, is_late into v_best, v_late from public.attempts
   where assignment_id = p_assignment and user_id = p_user and status = 'submitted'
   order by percent desc nulls last, submitted_at asc limit 1;
  if v_best is null then return null; end if;
  v_pts := round(v_best / 100.0 * v_a.points_possible, 2);
  insert into public.grades (assignment_id, student_id, points, status)
  values (p_assignment, p_user, v_pts, case when v_late then 'late' else null end)
  on conflict (assignment_id, student_id) do update
    set points = case when public.grades.is_override then public.grades.points else excluded.points end,
        status = case
          when public.grades.status = 'excused' then 'excused'
          when public.grades.is_override then public.grades.status
          else excluded.status end;
  return v_pts;
end;
$$;
revoke execute on function public._sync_grade(uuid, uuid) from public, anon, authenticated;

create or replace function public.submit_attempt(p_attempt uuid, p_game_score bigint default 0)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid      uuid := (select auth.uid());
  v_t        public.attempts;
  v_a        public.assignments;
  v_total    integer;
  v_percent  numeric;
  v_first    boolean;
  v_coins    integer;
  v_today    integer;
  v_points   numeric;
  v_medals   text[] := '{}';
  v_prof     public.profiles;
begin
  if v_uid is null then raise exception 'Not signed in' using errcode = '28000'; end if;
  select * into v_t from public.attempts where id = p_attempt for update;
  if not found or v_t.user_id <> v_uid then raise exception 'Attempt not found' using errcode = 'P0002'; end if;
  if v_t.status <> 'in_progress' then raise exception 'Already submitted' using errcode = 'P0001'; end if;
  select * into v_a from public.assignments where id = v_t.assignment_id;

  v_total := greatest(coalesce(array_length(v_t.question_order, 1), 0), 1);
  v_percent := round(v_t.correct_count * 100.0 / v_total, 2);
  v_first := not exists (select 1 from public.attempts where assignment_id = v_a.id and user_id = v_uid and status = 'submitted');

  update public.attempts set
    status = 'submitted', submitted_at = now(), percent = v_percent,
    game_score = greatest(0, least(coalesce(p_game_score, 0), 1000000000000)),
    is_late = v_a.due_at is not null and now() > v_a.due_at
  where id = p_attempt returning * into v_t;

  v_points := public._sync_grade(v_a.id, v_uid);

  -- Coins: generous on first submission, small for practice re-runs, daily cap 400 from assignments.
  v_coins := case when v_first then least(10 + 3 * v_t.correct_count, 120) else least(v_t.total_correct, 25) end;
  select coalesce(sum(delta), 0) into v_today from public.coin_ledger
   where user_id = v_uid and reason = 'assignment' and created_at > now() - interval '24 hours';
  v_coins := greatest(0, least(v_coins, 400 - v_today));
  if v_t.answered_count = 0 then v_coins := 0; end if;
  if v_coins > 0 then
    perform public._add_coins(v_uid, v_coins, 'assignment', v_a.id::text);
    update public.attempts set coins_awarded = v_coins where id = p_attempt;
  end if;

  update public.profiles set
    assignments_done   = assignments_done + (v_first)::int,
    questions_answered = questions_answered + v_t.total_answers,
    questions_correct  = questions_correct + v_t.total_correct,
    xp                 = xp + v_t.total_correct * 10 + 25
  where id = v_uid returning * into v_prof;

  if v_percent >= 100 and public._grant_medal(v_uid, 'medal_perfect') then v_medals := array_append(v_medals, 'medal_perfect'); end if;
  if v_prof.assignments_done >= 10 and public._grant_medal(v_uid, 'medal_scholar') then v_medals := array_append(v_medals, 'medal_scholar'); end if;
  if v_prof.questions_correct >= 100 and public._grant_medal(v_uid, 'medal_sharp') then v_medals := array_append(v_medals, 'medal_sharp'); end if;

  return jsonb_build_object(
    'percent', v_percent, 'points', v_points, 'points_possible', v_a.points_possible,
    'correct', v_t.correct_count, 'total', v_total, 'coins', v_coins,
    'is_late', v_t.is_late, 'medals', to_jsonb(v_medals));
end;
$$;

-- ---------------------------------------------------------------------------
-- Team actions (server-authoritative, spend credits earned by correct answers)
-- ---------------------------------------------------------------------------
create or replace function public.team_open_chest(p_attempt uuid)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid    uuid := (select auth.uid());
  v_t      public.attempts;
  v_a      public.assignments;
  v_team   public.teams;
  v_target public.teams;
  v_roll   numeric := random();
  v_kind   text;
  v_amount bigint := 0;
begin
  select * into v_t from public.attempts where id = p_attempt for update;
  if not found or v_t.user_id <> v_uid then raise exception 'Attempt not found' using errcode = 'P0002'; end if;
  if v_t.status <> 'in_progress' then raise exception 'Attempt is submitted' using errcode = 'P0001'; end if;
  select * into v_a from public.assignments where id = v_t.assignment_id;
  if v_a.mode <> 'team_vault' or v_t.team_id is null then raise exception 'Not a vault game' using errcode = 'P0001'; end if;
  if v_t.credits < 1 then raise exception 'Answer a question correctly to open a vault' using errcode = 'P0001'; end if;
  update public.attempts set credits = credits - 1 where id = p_attempt;

  select * into v_team from public.teams where id = v_t.team_id for update;
  if v_roll < 0.40 then
    v_kind := 'gold';   v_amount := (array[20,30,40,50,75])[1 + floor(random() * 5)::int];
  elsif v_roll < 0.55 then
    v_kind := 'bonus';  v_amount := least(greatest(v_team.score / 4, 25), 300);
  elsif v_roll < 0.70 then
    select * into v_target from public.teams
     where assignment_id = v_a.id and id <> v_team.id and score > 0
     order by score desc, random() limit 1 for update;
    if found then
      v_kind := 'steal'; v_amount := least(greatest(v_target.score * 15 / 100, 10), v_target.score, 250);
      update public.teams set score = score - v_amount where id = v_target.id;
    else
      v_kind := 'gold';  v_amount := 25;
    end if;
  elsif v_roll < 0.80 then
    v_kind := 'lose';   v_amount := -least(v_team.score / 10, 100);
  elsif v_roll < 0.90 then
    v_kind := 'nothing'; v_amount := 0;
  else
    v_kind := 'small';  v_amount := 10;
  end if;

  update public.teams set score = greatest(0, score + v_amount) where id = v_team.id returning * into v_team;
  insert into public.team_events (assignment_id, team_id, user_id, kind, amount, target_team_id)
  values (v_a.id, v_team.id, v_uid, v_kind, v_amount, v_target.id);
  return jsonb_build_object('kind', v_kind, 'amount', v_amount, 'team_score', v_team.score,
    'target', case when v_target.id is null then null else jsonb_build_object('id', v_target.id, 'name', v_target.name) end,
    'credits', v_t.credits - 1);
end;
$$;

create or replace function public.team_claim_tile(p_attempt uuid, p_tile integer)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid    uuid := (select auth.uid());
  v_t      public.attempts;
  v_a      public.assignments;
  v_size   integer;
  v_owner  uuid;
  v_cost   integer;
  v_x      integer;
  v_y      integer;
  v_adj    boolean;
begin
  select * into v_t from public.attempts where id = p_attempt for update;
  if not found or v_t.user_id <> v_uid then raise exception 'Attempt not found' using errcode = 'P0002'; end if;
  if v_t.status <> 'in_progress' then raise exception 'Attempt is submitted' using errcode = 'P0001'; end if;
  select * into v_a from public.assignments where id = v_t.assignment_id;
  if v_a.mode <> 'territory' or v_t.team_id is null then raise exception 'Not a territory game' using errcode = 'P0001'; end if;
  v_size := greatest(6, least(20, coalesce((v_a.settings->>'map_size')::int, 10)));
  if p_tile < 0 or p_tile >= v_size * v_size then raise exception 'Invalid tile' using errcode = 'P0001'; end if;

  perform pg_advisory_xact_lock(hashtext('territory:' || v_a.id::text));
  select team_id into v_owner from public.team_tiles where assignment_id = v_a.id and tile = p_tile;
  if v_owner = v_t.team_id then raise exception 'Your team already owns that tile' using errcode = 'P0001'; end if;
  v_cost := case when v_owner is null then 1 else 2 end;
  if v_t.credits < v_cost then
    raise exception 'You need % claim(s) for that tile — answer more questions!', v_cost using errcode = 'P0001';
  end if;

  -- Must border your team's land (unless your team has none yet)
  v_x := p_tile % v_size; v_y := p_tile / v_size;
  if exists (select 1 from public.team_tiles where assignment_id = v_a.id and team_id = v_t.team_id) then
    select exists (
      select 1 from public.team_tiles
       where assignment_id = v_a.id and team_id = v_t.team_id
         and ((tile = p_tile - 1 and v_x > 0) or (tile = p_tile + 1 and v_x < v_size - 1)
              or tile = p_tile - v_size or tile = p_tile + v_size)
    ) into v_adj;
    if not v_adj then raise exception 'Claim a tile next to your team''s land' using errcode = 'P0001'; end if;
  end if;

  update public.attempts set credits = credits - v_cost where id = p_attempt;
  insert into public.team_tiles (assignment_id, tile, team_id, claimed_by)
  values (v_a.id, p_tile, v_t.team_id, v_uid)
  on conflict (assignment_id, tile) do update set team_id = excluded.team_id, claimed_by = excluded.claimed_by, claimed_at = now();

  update public.teams t set score = (select count(*) from public.team_tiles tt where tt.team_id = t.id)
   where t.assignment_id = v_a.id and (t.id = v_t.team_id or t.id = v_owner);
  insert into public.team_events (assignment_id, team_id, user_id, kind, amount, target_team_id)
  values (v_a.id, v_t.team_id, v_uid, case when v_owner is null then 'claim' else 'capture' end, p_tile, v_owner);
  return jsonb_build_object('tile', p_tile, 'cost', v_cost, 'credits', v_t.credits - v_cost);
end;
$$;

-- ---------------------------------------------------------------------------
-- Live games
-- ---------------------------------------------------------------------------
create or replace function public.create_live_session(
  p_class uuid, p_set uuid, p_mode text, p_title text,
  p_settings jsonb default '{}'::jsonb, p_scheduled_for timestamptz default null,
  p_graded boolean default false, p_category uuid default null, p_points numeric default 100)
returns public.live_sessions
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid    uuid := (select auth.uid());
  v_s      public.live_sessions;
  v_aid    uuid;
  v_name   text;
  v_status text;
begin
  if not public.is_class_teacher(p_class) then raise exception 'Not your class' using errcode = '42501'; end if;
  if not public.owns_set(p_set) then raise exception 'Use a set from your library' using errcode = 'P0001'; end if;
  if not public.valid_mode('live', p_mode) then raise exception 'Unknown live mode' using errcode = 'P0001'; end if;
  if (select question_count from public.question_sets where id = p_set) < 1 then
    raise exception 'That set has no questions yet' using errcode = 'P0001';
  end if;
  v_status := case when p_scheduled_for is not null and p_scheduled_for > now() + interval '1 minute' then 'scheduled' else 'lobby' end;
  if v_status = 'lobby' and exists (select 1 from public.live_sessions where class_id = p_class and status in ('lobby','running')) then
    raise exception 'This class already has a live game going. End it first.' using errcode = 'P0001';
  end if;

  insert into public.live_sessions (class_id, host_id, set_id, mode, title, status, settings, scheduled_for)
  values (p_class, v_uid, p_set, p_mode, left(trim(p_title), 100), v_status,
          coalesce(p_settings, '{}'::jsonb), case when v_status = 'scheduled' then p_scheduled_for else null end)
  returning * into v_s;

  if coalesce(p_graded, false) then
    insert into public.assignments (class_id, created_by, set_id, title, play_type, mode, category_id,
                                    points_possible, is_graded, status, live_session_id, open_at)
    values (p_class, v_uid, p_set, left(trim(p_title), 100), 'live', p_mode, p_category,
            coalesce(p_points, 100), true, 'published', v_s.id, v_s.scheduled_for)
    returning id into v_aid;
    update public.live_sessions set assignment_id = v_aid where id = v_s.id returning * into v_s;
  end if;

  select display_name into v_name from public.profiles where id = v_uid;
  insert into public.stream_posts (class_id, author_id, kind, body, live_session_id)
  values (p_class, v_uid, 'live',
          coalesce(v_name, 'Your teacher') ||
          case when v_status = 'scheduled' then ' scheduled a live game: "' else ' started a live game: "' end
          || v_s.title || '"', v_s.id);
  return v_s;
end;
$$;

-- p_results: [{user_id, rank, score, correct, answered, team}]
create or replace function public.finish_live_session(p_session uuid, p_results jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid     uuid := (select auth.uid());
  v_s       public.live_sessions;
  v_a       public.assignments;
  v_r       jsonb;
  v_user    uuid;
  v_rank    integer;
  v_correct integer;
  v_answered integer;
  v_coins   integer;
  v_prof    public.profiles;
  v_count   integer := 0;
begin
  select * into v_s from public.live_sessions where id = p_session for update;
  if not found or v_s.host_id <> v_uid then raise exception 'Not your live game' using errcode = '42501'; end if;
  if v_s.status not in ('running','lobby') then raise exception 'This live game already ended' using errcode = 'P0001'; end if;
  if jsonb_typeof(p_results) <> 'array' then raise exception 'Results must be an array'; end if;
  if v_s.assignment_id is not null then
    select * into v_a from public.assignments where id = v_s.assignment_id;
  end if;

  if v_s.status = 'lobby' then
    update public.live_sessions set status = 'running' where id = p_session;
  end if;
  update public.live_sessions set status = 'ended' where id = p_session;

  for v_r in select * from jsonb_array_elements(p_results) loop
    begin
      v_user := (v_r->>'user_id')::uuid;
    exception when others then
      continue;
    end;
    continue when not exists (select 1 from public.class_members where class_id = v_s.class_id and user_id = v_user);
    continue when exists (select 1 from public.live_results where session_id = p_session and user_id = v_user);
    v_rank     := greatest(1, coalesce((v_r->>'rank')::int, 999));
    v_answered := greatest(0, least(coalesce((v_r->>'answered')::int, 0), 2000));
    v_correct  := greatest(0, least(coalesce((v_r->>'correct')::int, 0), v_answered));

    v_coins := case when v_answered = 0 then 0
                    else least(100, (case v_rank when 1 then 60 when 2 then 45 when 3 then 35 else 20 end) + least(v_correct, 40)) end;
    insert into public.live_results (session_id, user_id, rank, score, correct, answered, team, coins_awarded)
    values (p_session, v_user, v_rank, greatest(0, least(coalesce((v_r->>'score')::bigint, 0), 1000000000000)),
            v_correct, v_answered, left(v_r->>'team', 40), v_coins);
    if v_coins > 0 then
      perform public._add_coins(v_user, v_coins, 'live_game', p_session::text);
    end if;

    update public.profiles set
      games_played = games_played + (v_answered > 0)::int,
      games_won = games_won + (v_rank = 1 and v_answered > 0)::int,
      questions_answered = questions_answered + v_answered,
      questions_correct = questions_correct + v_correct,
      xp = xp + v_correct * 10 + case when v_answered > 0 then 50 else 0 end
    where id = v_user returning * into v_prof;

    if v_answered > 0 then perform public._grant_medal(v_user, 'medal_first_game'); end if;
    if v_rank = 1 and v_answered > 0 then perform public._grant_medal(v_user, 'medal_first_win'); end if;
    if v_prof.games_won >= 5 then perform public._grant_medal(v_user, 'medal_champion'); end if;
    if v_prof.questions_correct >= 100 then perform public._grant_medal(v_user, 'medal_sharp'); end if;

    if v_a.id is not null and v_a.is_graded then
      insert into public.grades (assignment_id, student_id, points, status)
      values (v_a.id, v_user,
              case when v_answered = 0 then 0 else round(v_correct * 1.0 / v_answered * v_a.points_possible, 2) end,
              case when v_answered = 0 then 'missing' else null end)
      on conflict (assignment_id, student_id) do update
        set points = case when public.grades.is_override then public.grades.points else excluded.points end,
            status = case when public.grades.is_override or public.grades.status = 'excused'
                          then public.grades.status else excluded.status end;
    end if;
    v_count := v_count + 1;
  end loop;

  -- Students in the class who never showed up get a missing grade on graded games
  if v_a.id is not null and v_a.is_graded then
    insert into public.grades (assignment_id, student_id, points, status)
    select v_a.id, m.user_id, 0, 'missing' from public.class_members m
     where m.class_id = v_s.class_id
       and not exists (select 1 from public.live_results r where r.session_id = p_session and r.user_id = m.user_id)
    on conflict (assignment_id, student_id) do nothing;
  end if;

  return jsonb_build_object('recorded', v_count);
end;
$$;

-- ===================== 20261011000600_realtime_storage.sql =====================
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

-- ===================== 20261011000700_catalog.sql =====================
-- ============================================================================
-- Cesium — shop catalog (items, medals, capsules)
-- Item art lives in the client (src/features/avatar/art.tsx) keyed by id.
-- ============================================================================

insert into public.items (id, name, description, slot, rarity, price, sort) values
  -- Head
  ('head_cap',        'Ball Cap',          'A classic.',                               'head', 'common',    null, 1),
  ('head_beanie',     'Beanie',            'Cozy and cool.',                           'head', 'common',    30,   2),
  ('head_bandana',    'Bandana',           'Ready for anything.',                      'head', 'common',    null, 3),
  ('head_party',      'Party Hat',         'Every day is a celebration.',              'head', 'common',    30,   4),
  ('head_cat',        'Cat Ears',          'Purr-fect.',                               'head', 'common',    null, 5),
  ('head_headphones', 'Headphones',        'Lo-fi beats to study to.',                 'head', 'uncommon',  null, 6),
  ('head_chef',       'Chef Hat',          'Cooking up answers.',                      'head', 'uncommon',  null, 7),
  ('head_cowboy',     'Cowboy Hat',        'Yeehaw.',                                  'head', 'uncommon',  null, 8),
  ('head_flowers',    'Flower Crown',      'Fresh picked.',                            'head', 'uncommon',  null, 9),
  ('head_bunny',      'Bunny Ears',        'Hop to it.',                               'head', 'uncommon',  null, 10),
  ('head_tophat',     'Top Hat',           'Very distinguished.',                      'head', 'rare',      null, 11),
  ('head_wizard',     'Wizard Hat',        'Knows every answer. Probably.',            'head', 'rare',      null, 12),
  ('head_viking',     'Viking Helmet',     'Raid the leaderboard.',                    'head', 'rare',      null, 13),
  ('head_propeller',  'Propeller Cap',     'Brain power, literally.',                  'head', 'rare',      null, 14),
  ('head_grad',       'Graduation Cap',    'Class dismissed.',                         'head', 'rare',      null, 15),
  ('head_crown',      'Royal Crown',       'Ruler of the classroom.',                  'head', 'epic',      null, 16),
  ('head_halo',       'Halo',              'Perfect attendance.',                      'head', 'epic',      null, 17),
  ('head_horns',      'Little Horns',      'Mischief managed.',                        'head', 'epic',      null, 18),
  ('head_astronaut',  'Astronaut Helmet',  'One small step for a student.',            'head', 'legendary', null, 19),
  ('head_atom',       'Orbit Crown',       'Electrons in perfect orbit.',              'head', 'mythic',    null, 20),
  -- Face
  ('face_glasses',    'Round Glasses',     'Studious.',                                'face', 'common',    30,   1),
  ('face_shades',     'Shades',            'Too cool for school.',                     'face', 'common',    40,   2),
  ('face_mustache',   'Mustache',          'Distinguished.',                           'face', 'common',    null, 3),
  ('face_blush',      'Blush',             'Aww.',                                     'face', 'common',    null, 4),
  ('face_goggles',    'Lab Goggles',       'Safety first.',                            'face', 'uncommon',  null, 5),
  ('face_star',       'Star Glasses',      'Born to shine.',                           'face', 'uncommon',  null, 6),
  ('face_heart',      'Heart Glasses',     'Love learning.',                           'face', 'uncommon',  null, 7),
  ('face_3d',         '3D Glasses',        'Whoa.',                                    'face', 'uncommon',  null, 8),
  ('face_monocle',    'Monocle',           'Indubitably.',                             'face', 'rare',      null, 9),
  ('face_eyepatch',   'Eyepatch',          'Arr.',                                     'face', 'rare',      null, 10),
  ('face_ninja',      'Ninja Mask',        'Silent but smart.',                        'face', 'rare',      null, 11),
  ('face_visor',      'Cyber Visor',       'Seeing the future.',                       'face', 'epic',      null, 12),
  ('face_laser',      'Laser Eyes',        'Focus mode: ON.',                          'face', 'legendary', null, 13),
  -- Body
  ('body_bowtie',     'Bow Tie',           'Dapper.',                                  'body', 'common',    30,   1),
  ('body_scarf',      'Scarf',             'Warm and stylish.',                        'body', 'common',    30,   2),
  ('body_tie',        'Necktie',           'Business casual.',                         'body', 'common',    null, 3),
  ('body_hoodie',     'Hoodie',            'Comfy.',                                   'body', 'uncommon',  null, 4),
  ('body_backpack',   'Backpack',          'Packed for class.',                        'body', 'uncommon',  null, 5),
  ('body_lei',        'Flower Lei',        'Aloha.',                                   'body', 'uncommon',  null, 6),
  ('body_labcoat',    'Lab Coat',          'Official scientist.',                      'body', 'rare',      null, 7),
  ('body_chain',      'Gold Chain',        'Bling.',                                   'body', 'rare',      null, 8),
  ('body_cape',       'Hero Cape',         'Saving the day.',                          'body', 'epic',      null, 9),
  ('body_wings',      'Wings',             'Soaring grades.',                          'body', 'epic',      null, 10),
  ('body_jetpack',    'Jetpack',           'To the top of the leaderboard.',           'body', 'legendary', null, 11),
  ('body_flames',     'Plasma Aura',       'Burning with knowledge.',                  'body', 'mythic',    null, 12),
  -- Backgrounds
  ('bg_lab',          'The Lab',           'Where it all began.',                      'background', 'common',    null, 1),
  ('bg_sunset',       'Sunset',            'Golden hour.',                             'background', 'common',    40,   2),
  ('bg_ocean',        'Ocean',             'Deep thoughts.',                           'background', 'common',    40,   3),
  ('bg_forest',       'Forest',            'Fresh air.',                               'background', 'common',    40,   4),
  ('bg_snow',         'Snowfall',          'Snow day!',                                'background', 'common',    40,   5),
  ('bg_space',        'Deep Space',        'To infinity.',                             'background', 'uncommon',  90,   6),
  ('bg_city',         'Night City',        'City lights.',                             'background', 'uncommon',  90,   7),
  ('bg_candy',        'Candy Land',        'Sweet.',                                   'background', 'uncommon',  null, 8),
  ('bg_grid',         'Synthwave',         'Retro future.',                            'background', 'uncommon',  90,   9),
  ('bg_matrix',       'Code Rain',         'There is no spoon.',                       'background', 'rare',      null, 10),
  ('bg_aurora',       'Aurora',            'Northern lights.',                         'background', 'rare',      null, 11),
  ('bg_rainbow',      'Rainbow',           'All the colors.',                          'background', 'rare',      null, 12),
  ('bg_volcano',      'Volcano',           'Hot streak.',                              'background', 'epic',      null, 13),
  ('bg_gold',         'Gold Vault',        'Rich in knowledge.',                       'background', 'epic',      null, 14),
  ('bg_galaxy',       'Galaxy',            'A universe of ideas.',                     'background', 'legendary', null, 15),
  ('bg_cesium',       'Cesium Glow',       'Element 55, glowing blue.',                'background', 'mythic',    null, 16),
  -- Medals (earned, never sold)
  ('medal_welcome',     'Welcome Aboard',   'Joined your first class.',                'medal', 'common',    null, 1),
  ('medal_first_game',  'Game On',          'Played your first live game.',            'medal', 'common',    null, 2),
  ('medal_first_win',   'Victory',          'Won a live game.',                        'medal', 'rare',      null, 3),
  ('medal_champion',    'Champion',         'Won 5 live games.',                       'medal', 'epic',      null, 4),
  ('medal_perfect',     'Perfect Score',    'Got 100% on an assignment.',              'medal', 'rare',      null, 5),
  ('medal_scholar',     'Scholar',          'Finished 10 assignments.',                'medal', 'uncommon',  null, 6),
  ('medal_sharp',       'Sharp Mind',       'Answered 100 questions correctly.',       'medal', 'rare',      null, 7),
  ('medal_collector',   'Collector',        'Collected 10 items.',                     'medal', 'uncommon',  null, 8),
  ('medal_big_spender', 'Big Spender',      'Spent 1,000 coins in the shop.',          'medal', 'epic',      null, 9),
  ('medal_streak',      'On a Roll',        'Claimed your daily reward 7 days in a row.', 'medal', 'rare',   null, 10),
  ('medal_educator',    'Educator',         'Teaches on Cesium.',                      'medal', 'legendary', null, 11);

insert into public.packs (id, name, description, price, color, sort) values
  ('starter', 'Starter Capsule', 'Mostly commons with a shot at something rare.',      25,  '#4c9a2a', 1),
  ('lab',     'Lab Capsule',     'Every item except mythics. Better odds at epics.',   60,  '#6440c8', 2),
  ('cosmic',  'Cosmic Capsule',  'Rare or better, guaranteed. The only mythic source.', 150, '#d65db1', 3);

insert into public.pack_items (pack_id, item_id, weight)
select 'starter', id, case rarity when 'common' then 60 when 'uncommon' then 30 when 'rare' then 10 end
  from public.items where slot <> 'medal' and rarity in ('common','uncommon','rare');

insert into public.pack_items (pack_id, item_id, weight)
select 'lab', id, case rarity when 'common' then 40 when 'uncommon' then 30 when 'rare' then 18 when 'epic' then 9 when 'legendary' then 3 end
  from public.items where slot <> 'medal' and rarity in ('common','uncommon','rare','epic','legendary');

insert into public.pack_items (pack_id, item_id, weight)
select 'cosmic', id, case rarity when 'rare' then 60 when 'epic' then 28 when 'legendary' then 10 when 'mythic' then 2 end
  from public.items where slot <> 'medal' and rarity in ('rare','epic','legendary','mythic');

-- ===================== 20261011000800_account.sql =====================
-- ============================================================================
-- Cesium — self-service account deletion
-- ============================================================================
create or replace function public.delete_my_account()
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare v_uid uuid := (select auth.uid());
begin
  if v_uid is null then raise exception 'Not signed in' using errcode = '28000'; end if;
  -- profiles, classes (for teachers), memberships, attempts, grades etc. cascade from auth.users
  delete from auth.users where id = v_uid;
end;
$$;
revoke execute on function public.delete_my_account() from public, anon;
grant execute on function public.delete_my_account() to authenticated;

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
