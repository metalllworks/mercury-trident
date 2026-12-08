\set ON_ERROR_STOP 1
create or replace function pg_temp.check(ok boolean, what text) returns void language plpgsql as $$ begin if not coalesce(ok, false) then raise exception 'FAILED: %', what; end if; end $$;
select public.cinnabar_signup_user('mu.one', 'Pass-Local-1', 'Mu One', 'student'), public.cinnabar_signup_user('mu.two', 'Pass-Local-1', 'Mu Two', 'student');
select set_config('t.a', (select id::text from auth.users where email = 'mu.one@users.cinnabar.invalid'), false), set_config('t.b', (select id::text from auth.users where email = 'mu.two@users.cinnabar.invalid'), false);
set role authenticated;
select set_config('request.jwt.claims', json_build_object('sub', current_setting('t.a'))::text, false);
insert into public.ea_saved (dz, song) values (3135556, '{"title":"Harder, Better, Faster, Stronger"}');
insert into public.ea_yt (dz, yt) values (3135556, 'yydNF8tuVmU');
do $$ begin insert into public.ea_yt (dz, yt) values (1, 'not a video id'); raise exception 'FAILED: bad id accepted'; exception when check_violation then null; end $$;
do $$ begin insert into public.ea_yt (dz, yt, found_by) values (2, 'yydNF8tuVmU', current_setting('t.b')::uuid); raise exception 'FAILED: insert as someone else'; exception when insufficient_privilege then null; end $$;
select set_config('request.jwt.claims', json_build_object('sub', current_setting('t.b'))::text, false);
select pg_temp.check((select count(*) from public.ea_saved) = 0, 'liked songs are private');
select pg_temp.check((select yt from public.ea_yt where dz = 3135556) = 'yydNF8tuVmU', 'matches are shared');
do $$ begin update public.ea_yt set yt = 'aaaaaaaaaaa' where dz = 3135556; if found then raise exception 'FAILED: match overwritten'; end if; exception when insufficient_privilege then null; end $$;
reset role;
select pg_temp.check((select yt from public.ea_yt where dz = 3135556) = 'yydNF8tuVmU', 'match unchanged');
select 'music tests ok';
