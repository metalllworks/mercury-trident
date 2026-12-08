-- Run after classroom_test.sql setup: psql -f supabase_stub.sql -f ../schema.sql -f ../classroom.sql -f ../forms.sql -f ../forms.sql -f forms_test.sql
insert into auth.users(id, email) values ('00000000-0000-0000-0000-00000000000a', 'teacher@example.test'), ('00000000-0000-0000-0000-00000000000b', 'student@example.test');
insert into public.profiles(id, email) values ('00000000-0000-0000-0000-00000000000a', 'teacher@example.test'), ('00000000-0000-0000-0000-00000000000b', 'student@example.test') on conflict do nothing;
create or replace function pg_temp.as_user(u text) returns void language plpgsql as $$ begin perform set_config('request.jwt.claims', json_build_object('sub', u)::text, false); end $$;
create or replace function pg_temp.check(ok boolean, what text) returns void language plpgsql as $$ begin if not coalesce(ok, false) then raise exception 'FAILED: %', what; end if; end $$;
set role authenticated;
select pg_temp.as_user('00000000-0000-0000-0000-00000000000a');
insert into public.fm_forms(title, quiz, questions) values ('Quiz', true, '[
 {"id":"q1","kind":"choice","text":"2+2?","options":["3","4"],"answer":"4","points":2,"required":true},
 {"id":"q2","kind":"checks","text":"Primes?","options":["2","4","5"],"answer":["2","5"]},
 {"id":"q3","kind":"short","text":"Capital of France?","answer":"Paris|paris city"},
 {"id":"q4","kind":"long","text":"Thoughts?"}]');
reset role; select set_config('t.form', (select id::text from public.fm_forms), false); set role authenticated;
select pg_temp.as_user('00000000-0000-0000-0000-00000000000b');
select pg_temp.check((select count(*) from public.fm_forms) = 0, 'student cannot read forms table');
select pg_temp.check(public.fm_open(current_setting('t.form')::uuid)::text not like '%"answer"%', 'answers stripped');
do $$ begin insert into public.fm_responses(form_id, answers) values (current_setting('t.form')::uuid, '{}'); raise exception 'FAILED: missing required accepted';
exception when raise_exception then if sqlerrm like 'FAILED%' then raise; end if; end $$;
insert into public.fm_responses(form_id, answers, score) values (current_setting('t.form')::uuid, '{"q1":"4","q2":["5","2"],"q3":"  PARIS ","q4":"fun"}', 999);
select pg_temp.check((public.fm_open(current_setting('t.form')::uuid) -> 'mine' ->> 'score')::numeric = 4 and (public.fm_open(current_setting('t.form')::uuid) -> 'mine' ->> 'max_score')::numeric = 4, 'scored 4/4 server side');
do $$ begin perform score from public.fm_responses; raise exception 'FAILED: read score column';
exception when insufficient_privilege then null; end $$;
do $$ begin insert into public.fm_responses(form_id, answers) values (current_setting('t.form')::uuid, '{"q1":"4"}'); raise exception 'FAILED: answered twice';
exception when raise_exception then if sqlerrm like 'FAILED%' then raise; end if; end $$;
select pg_temp.as_user('00000000-0000-0000-0000-00000000000a');
select pg_temp.check((select count(*) from public.fm_results(current_setting('t.form')::uuid)) = 1, 'owner sees results');
update public.fm_forms set accepting = false;
reset role;
select 'forms tests ok';
