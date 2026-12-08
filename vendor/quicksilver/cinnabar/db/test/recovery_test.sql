\set ON_ERROR_STOP 1
create or replace function pg_temp.check(ok boolean, what text) returns void language plpgsql as $$ begin if not coalesce(ok, false) then raise exception 'FAILED: %', what; end if; end $$;
select public.cinnabar_signup_user('phr.test', 'Pass-Local-1', 'Phrase Test', 'student');
select set_config('test.uid', (select id::text from auth.users where email = 'phr.test@users.cinnabar.invalid'), false);
set role authenticated;
select set_config('request.jwt.claims', json_build_object('sub', current_setting('test.uid'))::text, false);
select pg_temp.check(not public.cb_has_phrase(), 'no phrase yet');
do $$ begin perform public.cb_set_phrase('purple otter jumps high', 'wrong'); raise exception 'FAILED: set with wrong password'; exception when sqlstate '28P01' then null; end $$;
do $$ begin perform public.cb_set_phrase('two words', 'Pass-Local-1'); raise exception 'FAILED: short phrase'; exception when raise_exception then if sqlerrm like 'FAILED%' then raise; end if; end $$;
select public.cb_set_phrase('Purple  otter jumps HIGH', 'Pass-Local-1');
select pg_temp.check(public.cb_has_phrase(), 'phrase saved');
do $$ begin perform 1 from public.cb_recovery; raise exception 'FAILED: hashes readable'; exception when insufficient_privilege then null; end $$;
set role anon;
select pg_temp.check(not public.cb_recover('phr.test', 'purple otter jumps low', 'New-Pass-2'), 'wrong phrase refused');
select pg_temp.check(not public.cb_recover('nobody.here', 'purple otter jumps high', 'New-Pass-2'), 'unknown user gives false');
select pg_temp.check(public.cb_recover('PHR.test', 'purple otter jumps high', 'New-Pass-2'), 'right phrase resets');
reset role;
select pg_temp.check((select encrypted_password = extensions.crypt('New-Pass-2', encrypted_password) from auth.users where id = current_setting('test.uid')::uuid), 'new password works');
select pg_temp.check((select phrase not like '%otter%' from public.cb_recovery), 'phrase stored hashed');
set role anon;
do $$ declare i int; begin
  for i in 1..5 loop perform public.cb_recover('phr.test', 'bad guess number ' || i, 'New-Pass-3'); end loop;
  begin perform public.cb_recover('phr.test', 'purple otter jumps high', 'New-Pass-3'); raise exception 'FAILED: no lockout'; exception when sqlstate '53400' then null; end;
end $$;
reset role;
select 'recovery tests ok';
