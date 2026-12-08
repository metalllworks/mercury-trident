-- run after supabase_stub.sql, keys.sql, admin.sql, shop.sql, shop_districts.sql
\set ON_ERROR_STOP 1
select public.cb_admin_set_key('test-admin-key-0123456789');
insert into public.shop_districts values ('Los Angeles Unified', 'CA') on conflict do nothing;
do $$ declare r jsonb; o jsonb; k text; begin
  assert (select price_cents from public.shop_products where sku = 'finaledit') = 1000 and (select price_cents from public.shop_products where sku = 'pro') = 2000 and (select price_cents from public.shop_products where sku = 'pros_ult') = 12000;
  r := public.shop_admin('wrong-key-xxxxxxxxxx', 'orders'); assert r->>'ok' = 'false', 'wrong admin key accepted';
  o := public.shop_create_order('{"pro":2,"evil":1}'); assert o->>'ok' = 'false', 'unknown sku accepted';
  o := public.shop_create_order('{"pro":11}'); assert o->>'ok' = 'false', 'over 10 accepted';
  o := public.shop_create_order('{"pro":2,"cs_ult":1}'); assert o->>'ok' = 'true' and (o->>'total_cents')::int = 15000, o::text;
  r := public.shop_order_status((o->>'id')::uuid, repeat('0', 64)); assert r->>'ok' = 'false', 'wrong token accepted';
  r := public.shop_order_status((o->>'id')::uuid, o->>'token'); assert r->>'status' = 'pending' and r->'keys' = 'null'::jsonb, r::text;
  r := public.shop_admin('test-admin-key-0123456789', 'approve', jsonb_build_object('code', lower(o->>'code'))); assert r->>'ok' = 'true', r::text;
  r := public.shop_order_status((o->>'id')::uuid, o->>'token'); assert r->>'status' = 'paid' and jsonb_array_length(r->'keys') = 3, r::text;
  k := replace(r->'keys'->0->>'key', '-', '');
  assert k ~ '^[A-HJ-NP-Z2-9]{12}$', k;
  assert public.mk_key_edition(encode(digest('mercury-redeem:' || k, 'sha256'), 'hex')) in ('Mercury 1 Pro', 'Ult. For CS');
  assert public.mk_key_edition(repeat('a', 64)) is null;
  r := public.shop_admin('test-admin-key-0123456789', 'approve', jsonb_build_object('code', o->>'code')); assert r->>'ok' = 'false', 'double approve';
  -- Education needs a real district
  r := public.shop_create_order('{"edu_pro":1}'); assert r->>'error' like 'Education editions need%', r::text;
  r := public.shop_create_order('{"edu_pro":1}', 'Fake Pretend District', 'CA'); assert r->>'ok' = 'false', r::text;
  r := public.shop_create_order('{"edu_pro":1}', 'los angeles unified', 'ca'); assert r->>'ok' = 'true' and (r->>'total_cents')::int = 1500, r::text;
  assert (select school_district from public.shop_orders where code = r->>'code') = 'Los Angeles Unified, CA';
  assert jsonb_array_length(public.shop_district_search('angeles', 'CA')) >= 1;
  raise notice 'shop tests passed';
end $$;
set role anon;
do $$ begin perform 1 from public.shop_keys; raise exception 'anon read shop_keys'; exception when insufficient_privilege then raise notice 'anon blocked from shop_keys'; end $$;
do $$ begin perform 1 from public.mk_issued; raise exception 'anon read mk_issued'; exception when insufficient_privilege then raise notice 'anon blocked from mk_issued'; end $$;
do $$ begin perform public.shop_issue_key('pro', null); raise exception 'anon issued a key'; exception when insufficient_privilege then raise notice 'anon blocked from shop_issue_key'; end $$;
reset role;
