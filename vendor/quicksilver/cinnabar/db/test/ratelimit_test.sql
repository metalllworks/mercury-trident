-- Write limits: past the per-minute cap an insert is refused; other people and server-side work aren't affected.
insert into auth.users(id, email) values ('00000000-0000-0000-0000-0000000000a1', 'flood@example.test'), ('00000000-0000-0000-0000-0000000000b2', 'calm@example.test');
create or replace function pg_temp.as_user(u text) returns void language plpgsql as $$ begin perform set_config('request.jwt.claims', json_build_object('sub', u)::text, false); end $$;
select pg_temp.as_user('00000000-0000-0000-0000-0000000000a1');
set role authenticated;
do $$ declare i int; blocked boolean := false; begin
  for i in 1..5 loop insert into public.cr_classes(name, owner) values ('C' || i, auth.uid()); end loop;   -- the cap is 5 a minute
  begin insert into public.cr_classes(name, owner) values ('C6', auth.uid()); exception when others then blocked := sqlerrm like 'Slow down%'; end;
  if not blocked then raise exception 'FAILED: the 6th class in a minute was allowed'; end if;
  begin insert into public.cr_classes(name, owner) values ('C7', auth.uid()); exception when others then blocked := sqlerrm like 'Slow down%'; end;
  if not blocked then raise exception 'FAILED: still blocked after a refused insert'; end if;
end $$;
reset role; select pg_temp.as_user('00000000-0000-0000-0000-0000000000b2'); set role authenticated;
insert into public.cr_classes(name, owner) values ('Mine', auth.uid());   -- someone else is not affected
reset role;
do $$ begin
  if (select count(*) from public.cr_classes where name like 'C%') <> 5 then raise exception 'FAILED: wrong number of classes kept'; end if;
  begin perform 1 from public.cb_rate; end;
end $$;
set role authenticated;
do $$ begin perform 1 from public.cb_rate; raise exception 'FAILED: cb_rate is readable through the API'; exception when insufficient_privilege then null; end $$;
reset role;
select 'ratelimit tests ok';
