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
