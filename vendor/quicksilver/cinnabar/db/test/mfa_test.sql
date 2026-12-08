\set ON_ERROR_STOP 1
create or replace function pg_temp.check(ok boolean, what text) returns void language plpgsql as $$ begin if not coalesce(ok, false) then raise exception 'FAILED: %', what; end if; end $$;
select public.cinnabar_signup_user('mfa.test', 'Pass-Local-1', 'Mfa Test', 'student');
select set_config('test.uid', (select id::text from auth.users where email = 'mfa.test@users.cinnabar.invalid'), false);
set role authenticated;
select set_config('request.jwt.claims', json_build_object('sub', current_setting('test.uid'), 'aal', 'aal1')::text, false);
select pg_temp.check((select count(*) from public.profiles where id = current_setting('test.uid')::uuid) = 1, 'no factor: password session sees own profile');
reset role;
insert into auth.mfa_factors (user_id, status) values (current_setting('test.uid')::uuid, 'unverified');
set role authenticated;
select pg_temp.check((select count(*) from public.profiles where id = current_setting('test.uid')::uuid) = 1, 'unverified factor does not lock');
reset role;
update auth.mfa_factors set status = 'verified';
set role authenticated;
select pg_temp.check((select count(*) from public.profiles) = 0, 'verified factor: password-only session sees nothing');
select set_config('request.jwt.claims', json_build_object('sub', current_setting('test.uid'), 'aal', 'aal2')::text, false);
select pg_temp.check((select count(*) from public.profiles where id = current_setting('test.uid')::uuid) = 1, 'after the code: profile visible');
reset role;
select 'mfa tests ok';
