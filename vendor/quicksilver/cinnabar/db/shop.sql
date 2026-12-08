-- Mercury key shop. Buyers pay by Cash App with the order code in the note; the publisher checks Cash App and approves the
-- order with the admin key (cb_admin, admin.sql). Only then are keys taken from the pool and shown to whoever holds the order's
-- secret token. The token is returned once at checkout and only its sha256 is stored. Idempotent; run after keys.sql and admin.sql.

create table if not exists public.shop_products (
  sku text primary key check (sku in ('pro', 'ultimate', 'pros_pro', 'pros_ult', 'cs_pro', 'cs_ult', 'edu_pro', 'edu_ult')),
  name text not null,
  price_cents int check (price_cents is null or price_cents between 100 and 100000),   -- null = not for sale yet
  sort int not null default 0
);
alter table public.shop_products add column if not exists edu boolean not null default false;
alter table public.shop_products drop constraint if exists shop_products_sku_check;
alter table public.shop_products add constraint shop_products_sku_check check (sku in ('pro', 'ultimate', 'pros_pro', 'pros_ult', 'cs_pro', 'cs_ult', 'edu_pro', 'edu_ult', 'finaledit'));
insert into public.shop_products (sku, name, price_cents, sort, edu) values
  ('pro', 'Mercury 1 Pro', 2000, 1, false), ('ultimate', 'Mercury 1 Ultimate', 10000, 2, false),
  ('pros_pro', 'Pro. but MORE Pro', 3000, 3, false), ('pros_ult', 'Ult. For Pros', 12000, 4, false),
  ('cs_pro', 'Pro. For CS', 2500, 5, false), ('cs_ult', 'Ult. For CS', 11000, 6, false),
  ('edu_pro', 'Pro. For Education', 1500, 7, true), ('edu_ult', 'Ult. For Education', 8000, 8, true),
  ('finaledit', 'Final Edit Ultimate', 1000, 9, false)
on conflict (sku) do nothing;

-- Real US school districts (NCES Common Core of Data, via the Urban Institute Education Data Portal). Filled by shop_districts.sql.
create table if not exists public.shop_districts (
  name text not null,
  state text not null check (state ~ '^[A-Z]{2}$'),
  primary key (state, name)
);
create index if not exists shop_districts_lname on public.shop_districts (lower(name));
alter table public.shop_districts enable row level security;
revoke all on public.shop_districts from anon, authenticated;

create or replace function public.shop_district_search(p_q text, p_state text) returns jsonb
language sql stable security definer set search_path = public as $$
  select coalesce(jsonb_agg(name order by name), '[]') from (select name from public.shop_districts
    where state = upper(p_state) and char_length(coalesce(p_q, '')) between 2 and 80 and lower(name) like '%' || replace(replace(lower(p_q), '%', ''), '_', '') || '%' order by name limit 12) x
$$;
revoke all on function public.shop_district_search(text, text) from public;
grant execute on function public.shop_district_search(text, text) to anon, authenticated;

-- School email check for Education editions: a 6-digit code is emailed by the shop-email Edge Function (it alone may call
-- shop_email_start); the buyer types it back and gets a one-hour token that checkout needs. Only hashes are stored.
create table if not exists public.shop_email_checks (
  id uuid primary key default gen_random_uuid(),
  email text not null,
  district text not null,
  state text not null,
  code_hash text not null,
  tries int not null default 0,
  token_hash text,
  created_at timestamptz not null default now(),
  verified_at timestamptz
);
create index if not exists shop_email_checks_email on public.shop_email_checks (email, created_at);
alter table public.shop_email_checks enable row level security;
revoke all on public.shop_email_checks from anon, authenticated;

-- 'school' = any domain an organisation owns; 'personal' = an address anyone can get free (webmail, ISP mail, disposable).
create or replace function public.shop_email_kind(p_email text) returns text
language sql immutable set search_path = '' as $$
  select case
    when p_email !~ '^[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+$' then 'bad'
    when split_part(p_email, '@', 2) ~ '^(gmail|googlemail|outlook|hotmail|live|msn|yahoo|ymail|rocketmail|aol|aim|icloud|me|mac|proton|protonmail|pm|gmx|mail|email|zoho|zohomail|yandex|tutanota|tuta|tutamail|fastmail|hey|duck|mailfence|hushmail|posteo|mailbox|runbox|disroot|riseup|cock|qq|163|126|yeah|sina|sohu|naver|daum|hanmail|kakao|web|freenet|t-online|libero|virgilio|laposte|orange|free|sfr|wanadoo|seznam|wp|o2|onet|interia|rediffmail|lycos|inbox|mail2world|att|sbcglobal|bellsouth|comcast|xfinity|verizon|cox|charter|spectrum|earthlink|optonline|frontier|centurylink|windstream|juno|netzero|btinternet|sky|virginmedia|talktalk|shaw|rogers|sympatico|telus|bigpond|optusnet|guerrillamail|sharklasers|mailinator|10minutemail|temp-mail|tempmail|yopmail|trashmail|getnada|maildrop|dispostable|throwawaymail|emailondeck|mohmal|burnermail|anonaddy|addy|simplelogin|33mail|mozmail|privaterelay\.appleid)\.[a-z]{2,3}(\.[a-z]{2})?$'
      then 'personal'
    else 'school' end
$$;

create or replace function public.shop_email_start(p_email text, p_district text, p_state text) returns jsonb
language plpgsql security definer set search_path = public, extensions as $$
declare e text := lower(trim(p_email)); k text := public.shop_email_kind(lower(trim(p_email))); code text; d text;
begin
  if k = 'bad' then return jsonb_build_object('ok', false, 'error', 'That isn''t an email address.'); end if;
  if k = 'personal' then return jsonb_build_object('ok', false, 'error', 'Use your school email, not a personal one.'); end if;
  select name into d from public.shop_districts where state = upper(trim(p_state)) and lower(name) = lower(trim(p_district));
  if d is null then return jsonb_build_object('ok', false, 'error', 'Pick your school district from the list. It has to be a real US school district.'); end if;
  if (select count(*) from public.shop_email_checks where email = e and created_at > now() - interval '1 hour') >= 3
     or (select count(*) from public.shop_email_checks where created_at > now() - interval '1 minute') >= 10 then
    return jsonb_build_object('ok', false, 'error', 'Too many codes sent. Wait a while, then try again.');
  end if;
  code := lpad((('x' || encode(gen_random_bytes(4), 'hex'))::bit(32)::bigint % 1000000)::text, 6, '0');
  insert into public.shop_email_checks (email, district, state, code_hash) values (e, d, upper(trim(p_state)), encode(digest(e || ':' || code, 'sha256'), 'hex'));
  return jsonb_build_object('ok', true, 'email', e, 'code', code, 'district', d);
end $$;
revoke all on function public.shop_email_start(text, text, text) from public, anon, authenticated;
grant execute on function public.shop_email_start(text, text, text) to service_role;

create or replace function public.shop_email_confirm(p_email text, p_code text) returns jsonb
language plpgsql security definer set search_path = public, extensions as $$
declare e text := lower(trim(p_email)); c public.shop_email_checks; tok text;
begin
  select * into c from public.shop_email_checks where email = e and verified_at is null and created_at > now() - interval '15 minutes' order by created_at desc limit 1 for update;
  if not found then return jsonb_build_object('ok', false, 'error', 'That code has expired. Send a new one.'); end if;
  if c.tries >= 5 then return jsonb_build_object('ok', false, 'error', 'Too many wrong codes. Send a new one.'); end if;
  if encode(digest(e || ':' || trim(coalesce(p_code, '')), 'sha256'), 'hex') <> c.code_hash then
    update public.shop_email_checks set tries = tries + 1 where id = c.id;
    return jsonb_build_object('ok', false, 'error', 'Wrong code.');
  end if;
  tok := encode(gen_random_bytes(32), 'hex');
  update public.shop_email_checks set verified_at = now(), token_hash = encode(digest(tok, 'sha256'), 'hex') where id = c.id;
  return jsonb_build_object('ok', true, 'token', tok, 'district', c.district, 'state', c.state);
end $$;
revoke all on function public.shop_email_confirm(text, text) from public;
grant execute on function public.shop_email_confirm(text, text) to anon, authenticated;
alter table public.shop_products enable row level security;
drop policy if exists shop_products_read on public.shop_products;
create policy shop_products_read on public.shop_products for select using (true);
revoke all on public.shop_products from anon, authenticated;
grant select on public.shop_products to anon, authenticated;

create table if not exists public.shop_orders (
  id uuid primary key default gen_random_uuid(),
  code text not null unique,
  token_hash text not null,
  items jsonb not null,
  total_cents int not null,
  status text not null default 'pending' check (status in ('pending', 'paid', 'cancelled')),
  created_at timestamptz not null default now(),
  paid_at timestamptz
);
alter table public.shop_orders add column if not exists school_email text;
alter table public.shop_orders add column if not exists school_district text;
alter table public.shop_orders add column if not exists school_check text;
alter table public.shop_orders enable row level security;
revoke all on public.shop_orders from anon, authenticated;

create table if not exists public.shop_keys (
  key text primary key check (key ~ '^[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}$'),
  sku text not null references public.shop_products(sku),
  order_id uuid references public.shop_orders(id),
  added_at timestamptz not null default now()
);
alter table public.shop_keys enable row level security;
revoke all on public.shop_keys from anon, authenticated;

create or replace function public.shop_stock() returns jsonb
language sql stable security definer set search_path = public as $$
  select coalesce(jsonb_object_agg(p.sku, (select count(*) from public.shop_keys k where k.sku = p.sku and k.order_id is null)), '{}') from public.shop_products p
$$;
revoke all on function public.shop_stock() from public;
grant execute on function public.shop_stock() to anon, authenticated;

-- p_items: {"pro": 1, "ultimate": 2}. Prices come from shop_products, never from the browser.
drop function if exists public.shop_create_order(jsonb);
drop function if exists public.shop_create_order(jsonb, text);
create or replace function public.shop_create_order(p_items jsonb, p_district text default null, p_state text default null) returns jsonb
language plpgsql security definer set search_path = public, extensions as $$
declare total int := 0; clean jsonb := '{}'; k text; q int; pr public.shop_products; tok text; c text; oid uuid; edu boolean := false; d text;
begin
  if jsonb_typeof(p_items) is distinct from 'object' then return jsonb_build_object('ok', false, 'error', 'Your cart is empty.'); end if;
  -- flood guard: anyone can call this without an account
  if (select count(*) from public.shop_orders where created_at > now() - interval '1 minute') >= 20
     or (select count(*) from public.shop_orders where status = 'pending' and created_at > now() - interval '3 days') >= 300 then
    return jsonb_build_object('ok', false, 'error', 'The shop is busy. Try again in a few minutes.');
  end if;
  for k in select jsonb_object_keys(p_items) loop
    select * into pr from public.shop_products where sku = k;
    if not found or pr.price_cents is null then return jsonb_build_object('ok', false, 'error', 'That edition is not for sale yet.'); end if;
    begin q := (p_items->>k)::int; exception when others then q := 0; end;
    if q is null or q < 1 or q > 10 then return jsonb_build_object('ok', false, 'error', 'Choose between 1 and 10 of each edition.'); end if;
    clean := clean || jsonb_build_object(k, q); total := total + q * pr.price_cents; edu := edu or pr.edu;
  end loop;
  if clean = '{}' then return jsonb_build_object('ok', false, 'error', 'Your cart is empty.'); end if;
  if edu then
    select name || ', ' || state into d from public.shop_districts where state = upper(trim(coalesce(p_state, ''))) and lower(name) = lower(trim(coalesce(p_district, '')));
    if d is null then return jsonb_build_object('ok', false, 'error', 'Education editions need your school district. Pick your state, then a real US school district from the list.'); end if;
  end if;
  tok := encode(gen_random_bytes(32), 'hex');
  loop
    c := 'MK-' || upper(substr(translate(encode(gen_random_bytes(8), 'base64'), '+/=01OIl', ''), 1, 6));
    exit when length(c) = 9 and not exists (select 1 from public.shop_orders where code = c);
  end loop;
  insert into public.shop_orders (code, token_hash, items, total_cents, school_email, school_district, school_check)
    values (c, encode(digest(tok, 'sha256'), 'hex'), clean, total, null, d, null) returning id into oid;
  return jsonb_build_object('ok', true, 'id', oid, 'code', c, 'token', tok, 'total_cents', total, 'items', clean);
end $$;
revoke all on function public.shop_create_order(jsonb, text, text) from public;
grant execute on function public.shop_create_order(jsonb, text, text) to anon, authenticated;

create or replace function public.shop_order_status(p_id uuid, p_token text) returns jsonb
language plpgsql stable security definer set search_path = public, extensions as $$
declare o public.shop_orders;
begin
  select * into o from public.shop_orders where id = p_id;
  if not found or p_token !~ '^[0-9a-f]{64}$' or encode(digest(p_token, 'sha256'), 'hex') <> o.token_hash then
    return jsonb_build_object('ok', false, 'error', 'No such order.');
  end if;
  return jsonb_build_object('ok', true, 'code', o.code, 'status', o.status, 'total_cents', o.total_cents, 'items', o.items, 'created_at', o.created_at,
    'keys', case when o.status = 'paid' then (select coalesce(jsonb_agg(jsonb_build_object('edition', p.name, 'key', k.key) order by k.sku, k.key), '[]')
                                             from public.shop_keys k join public.shop_products p using (sku) where k.order_id = o.id) end);
end $$;
revoke all on function public.shop_order_status(uuid, text) from public;
grant execute on function public.shop_order_status(uuid, text) to anon, authenticated;

-- Keys made on approval. Mercury ships hashes only of keys made before its release, so it also asks mk_key_edition
-- (with the same one-way hash it sends to mk_redeem) which edition a newer key is.
create table if not exists public.mk_issued (
  code text primary key check (code ~ '^[0-9a-f]{64}$'),
  edition text not null,
  at timestamptz not null default now()
);
alter table public.mk_issued enable row level security;
revoke all on public.mk_issued from anon, authenticated;

create or replace function public.shop_issue_key(p_sku text, p_order uuid) returns text
language plpgsql security definer set search_path = public, extensions as $$
declare abc constant text := 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'; b bytea; raw text; i int; ed text;
begin
  select name into ed from public.shop_products where sku = p_sku;
  loop
    b := gen_random_bytes(12); raw := '';
    for i in 0..11 loop raw := raw || substr(abc, get_byte(b, i) % 32 + 1, 1); end loop;   -- 256 is a multiple of 32: no bias
    exit when not exists (select 1 from public.mk_issued where code = encode(digest('mercury-redeem:' || raw, 'sha256'), 'hex'));
  end loop;
  insert into public.mk_issued (code, edition) values (encode(digest('mercury-redeem:' || raw, 'sha256'), 'hex'), ed);
  insert into public.shop_keys (key, sku, order_id) values (substr(raw, 1, 4) || '-' || substr(raw, 5, 4) || '-' || substr(raw, 9, 4), p_sku, p_order);
  return raw;
end $$;
revoke all on function public.shop_issue_key(text, uuid) from public, anon, authenticated;

create or replace function public.mk_key_edition(p_code text) returns text
language sql stable security definer set search_path = public as $$
  select edition from public.mk_issued where code = p_code and p_code ~ '^[0-9a-f]{64}$'
$$;
revoke all on function public.mk_key_edition(text) from public;
grant execute on function public.mk_key_edition(text) to anon, authenticated;

-- Admin: actions orders | approve {code} | cancel {code} | price {sku, cents} | add_keys {sku, keys:[...]}
create or replace function public.shop_admin(p_key text, p_action text, p_args jsonb default '{}') returns jsonb
language plpgsql security definer set search_path = public as $$
declare chk jsonb; o public.shop_orders; k text; q int; got int; added int := 0; r jsonb;
begin
  chk := public.cb_admin(p_key, 'check');   -- counts wrong keys and locks out, same as every admin action
  if not (chk->>'ok')::boolean then return chk; end if;
  p_args := coalesce(p_args, '{}');
  if p_action = 'orders' then
    select coalesce(jsonb_agg(jsonb_build_object('code', code, 'status', status, 'total_cents', total_cents, 'items', items, 'created_at', created_at, 'paid_at', paid_at, 'school_email', school_email, 'school_district', school_district, 'school_check', school_check) order by created_at desc), '[]') into r
      from (select * from public.shop_orders order by created_at desc limit 100) x;
    return jsonb_build_object('ok', true, 'orders', r, 'stock', public.shop_stock(), 'products', (select jsonb_agg(to_jsonb(p) order by sort) from public.shop_products p));
  elsif p_action in ('approve', 'cancel') then
    select * into o from public.shop_orders where code = upper(trim(p_args->>'code')) for update;
    if not found then return jsonb_build_object('ok', false, 'error', 'No order with that code.'); end if;
    if o.status <> 'pending' then return jsonb_build_object('ok', false, 'error', 'That order is already ' || o.status || '.'); end if;
    if p_action = 'cancel' then update public.shop_orders set status = 'cancelled' where id = o.id; return jsonb_build_object('ok', true); end if;
    for k in select jsonb_object_keys(o.items) loop
      q := (o.items->>k)::int;
      for got in 1..q loop perform public.shop_issue_key(k, o.id); end loop;
    end loop;
    update public.shop_orders set status = 'paid', paid_at = now() where id = o.id;
    return jsonb_build_object('ok', true);
  elsif p_action = 'price' then
    update public.shop_products set price_cents = nullif(p_args->>'cents', '')::int where sku = p_args->>'sku';
    if not found then return jsonb_build_object('ok', false, 'error', 'No such edition.'); end if;
    return jsonb_build_object('ok', true);
  elsif p_action = 'add_keys' then
    if not exists (select 1 from public.shop_products where sku = p_args->>'sku') then return jsonb_build_object('ok', false, 'error', 'No such edition.'); end if;
    for k in select upper(trim(jsonb_array_elements_text(p_args->'keys'))) loop
      if k !~ '^[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}$' then continue; end if;
      insert into public.shop_keys (key, sku) select k, p_args->>'sku' where not exists (select 1 from public.cb_account_keys a where a.key = k) on conflict do nothing;   -- a key already given to an account is never sold
      if found then added := added + 1; end if;
    end loop;
    return jsonb_build_object('ok', true, 'added', added);
  end if;
  return jsonb_build_object('ok', false, 'error', 'Unknown action.');
end $$;
revoke all on function public.shop_admin(text, text, jsonb) from public;
grant execute on function public.shop_admin(text, text, jsonb) to anon, authenticated;
