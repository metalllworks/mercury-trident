-- psql -f supabase_stub.sql -f ../schema.sql -f ../signup.sql -f ../cesium.sql -f cesium_test.sql
-- Teacher and student are edu accounts (made through cinnabar_signup with the school box ticked); "office" is not.
select public.cinnabar_signup_user('teacher', 'pw-teacher-1', 'Ms T', 'teacher');
select public.cinnabar_signup_user('student', 'pw-student-1', 'Sam', 'teacher');
select public.cinnabar_signup_user('office', 'pw-office-1', 'Olly', 'work');
create or replace function pg_temp.uid(e text) returns text language sql as $$ select id::text from auth.users where email = e $$;
create or replace function pg_temp.as_user(e text) returns void language plpgsql as $$ begin perform set_config('request.jwt.claims', json_build_object('sub', pg_temp.uid(e))::text, false); end $$;
create or replace function pg_temp.check(ok boolean, what text) returns void language plpgsql as $$ begin if not coalesce(ok, false) then raise exception 'FAILED: %', what; end if; end $$;
select pg_temp.check((select count(*) from public.profiles where edu) = 2, 'school box sets profiles.edu');
select pg_temp.check((select encrypted_password from auth.users where email = 'office@users.cinnabar.invalid') like '$2%', 'password stored as bcrypt hash');
grant select on auth.users to authenticated;  -- only so pg_temp.uid() works while acting as a user in this test
set role authenticated;

-- a non-edu account sees nothing and can't call anything
select pg_temp.as_user('office@users.cinnabar.invalid');
select pg_temp.check(not public.ce_is_edu(), 'office is not edu');
do $$ begin perform public.ce_enroll('student'); raise exception 'FAILED: non-edu enrolled';
exception when insufficient_privilege then null; end $$;
select pg_temp.check((select count(*) from public.ce_items) = 0, 'non-edu cannot even read the shop catalog');
do $$ begin perform public.ce_claim_daily_reward(); raise exception 'FAILED: non-edu called an RPC';
exception when insufficient_privilege then null; end $$;

-- teacher enrolls and makes a class; student joins it by code
select pg_temp.as_user('teacher@users.cinnabar.invalid');
select public.ce_enroll('teacher', 'Ms T');
select public.ce_enroll('teacher', 'again');   -- second call is a no-op
select pg_temp.check((select role from public.ce_profiles) = 'teacher' and (select count(*) from public.ce_profiles where id = auth.uid()) = 1, 'teacher profile');
select pg_temp.check((select count(*) from public.ce_items) > 0, 'edu reads the catalog');
reset role; select set_config('t.class', (select '1'), false); set role authenticated;
do $$ declare r record; begin
  perform public.ce_create_class('Algebra', '1', false);
  perform set_config('t.class', (select id::text from public.ce_classes limit 1), false);
end $$;
select pg_temp.check((select count(*) from public.ce_classes) = 1, 'class created');
reset role; select set_config('t.code', (select code from public.ce_classes limit 1), false); set role authenticated;

select pg_temp.as_user('student@users.cinnabar.invalid');
select public.ce_enroll('teacher', 'Sneaky', 'wrong-code');   -- no teacher code set on this server, so this is allowed by design
reset role; delete from public.ce_coin_ledger where user_id = pg_temp.uid('student@users.cinnabar.invalid')::uuid; delete from public.ce_inventory where user_id = pg_temp.uid('student@users.cinnabar.invalid')::uuid; delete from public.ce_profiles where id = pg_temp.uid('student@users.cinnabar.invalid')::uuid;
insert into public.ce_app_config(key, value) values ('teacher_signup_code', 'letmein') on conflict (key) do update set value = excluded.value;
set role authenticated; select pg_temp.as_user('student@users.cinnabar.invalid');
do $$ begin perform public.ce_enroll('teacher', 'Sneaky', 'wrong-code'); raise exception 'FAILED: teacher code ignored';
exception when raise_exception then if sqlerrm like 'FAILED%' then raise; end if; end $$;
select public.ce_enroll('student', 'Sam');
select pg_temp.check((select coins from public.ce_profiles where id = auth.uid()) = 100, 'student welcome coins');
select public.ce_join_class(current_setting('t.code'));
select pg_temp.check((select count(*) from public.ce_classes) = 1, 'student sees the class after joining');
do $$ begin update public.ce_profiles set is_admin = true where id = auth.uid(); exception when insufficient_privilege then null; end $$;
select pg_temp.check(not (select is_admin from public.ce_profiles where id = auth.uid()), 'student cannot make themself admin');

-- "delete my account" only leaves Cesium: the Cinnabar account stays
select public.ce_delete_my_account();
reset role;
select pg_temp.check((select count(*) from auth.users where email = 'student@users.cinnabar.invalid') = 1, 'Cinnabar account kept');
select pg_temp.check((select count(*) from public.ce_profiles where id = pg_temp.uid('student@users.cinnabar.invalid')::uuid) = 0, 'Cesium profile removed');
select pg_temp.check(not exists (select 1 from pg_proc where proname in ('ce_admin_create_test_users', 'ce_handle_new_user', 'ce_auto_confirm_email')), 'Cesium-only account code is gone');
select pg_temp.check(not exists (select 1 from pg_trigger t join pg_class c on c.oid = t.tgrelid join pg_namespace n on n.oid = c.relnamespace where n.nspname = 'auth' and t.tgname like 'ce\_%'), 'no Cesium triggers on auth.users');
select 'cesium tests ok';
