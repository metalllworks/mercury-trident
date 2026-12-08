-- Local test for db/classroom.sql on plain Postgres with a minimal Supabase stand-in.
-- Run: psql -v ON_ERROR_STOP=1 -f supabase_stub.sql -f ../schema.sql -f ../classroom.sql -f ../classroom.sql -f classroom_test.sql
-- Each check raises an exception on failure; the last line prints "classroom tests ok".
insert into auth.users(id, email) values
  ('00000000-0000-0000-0000-00000000000a', 'teacher@example.test'),
  ('00000000-0000-0000-0000-00000000000b', 'student@example.test'),
  ('00000000-0000-0000-0000-00000000000c', 'outsider@example.test');
insert into public.profiles(id, email, display_name) values
  ('00000000-0000-0000-0000-00000000000a', 'teacher@example.test', 'Teacher'),
  ('00000000-0000-0000-0000-00000000000b', 'student@example.test', 'Student'),
  ('00000000-0000-0000-0000-00000000000c', 'outsider@example.test', 'Outsider') on conflict do nothing;

create or replace function pg_temp.as_user(u text) returns void language plpgsql as $$
begin perform set_config('request.jwt.claims', json_build_object('sub', u, 'email', (select email from public.profiles where id = u::uuid))::text, false); end $$;
create or replace function pg_temp.check(ok boolean, what text) returns void language plpgsql as $$
begin if not coalesce(ok, false) then raise exception 'FAILED: %', what; end if; end $$;

set role authenticated;
-- teacher makes a class and is its teacher
select pg_temp.as_user('00000000-0000-0000-0000-00000000000a');
insert into public.cr_classes(name) values ('Biology');
select pg_temp.check((select count(*) from public.cr_members where role = 'teacher') = 1, 'creator becomes teacher');
-- outsider can't see it
select pg_temp.as_user('00000000-0000-0000-0000-00000000000c');
select pg_temp.check((select count(*) from public.cr_classes) = 0, 'outsider cannot see class');
-- student joins with the code
select pg_temp.as_user('00000000-0000-0000-0000-00000000000b');
select pg_temp.check((select count(*) from public.cr_classes) = 0, 'student sees nothing before joining');
reset role;
select set_config('test.code', (select code from public.cr_classes limit 1), false);
select set_config('test.class', (select id::text from public.cr_classes limit 1), false);
set role authenticated;
select public.cr_join(current_setting('test.code'));
select pg_temp.check((select count(*) from public.cr_classes) = 1, 'student sees class after joining');
-- a student can't post an assignment, only a question
do $$ begin
  insert into public.cr_posts(class_id, kind, title) values (current_setting('test.class')::uuid, 'assignment', 'fake');
  raise exception 'FAILED: student posted an assignment';
exception when insufficient_privilege then null; end $$;
insert into public.cr_posts(class_id, kind, body) values (current_setting('test.class')::uuid, 'question', 'Is the lab on Friday?');
-- a student can't make themself a teacher
do $$ begin
  insert into public.cr_members(class_id, user_id, role) values (current_setting('test.class')::uuid, auth.uid(), 'teacher');
  raise exception 'FAILED: student promoted themself';
exception when insufficient_privilege then null; end $$;
-- teacher posts an assignment
select pg_temp.as_user('00000000-0000-0000-0000-00000000000a');
insert into public.cr_posts(class_id, kind, title, points, due_at) values (current_setting('test.class')::uuid, 'assignment', 'Lab report', 50, now() + interval '1 day');
reset role; select set_config('test.post', (select id::text from public.cr_posts where kind = 'assignment'), false); set role authenticated;
-- student hands in and tries to grade themself
select pg_temp.as_user('00000000-0000-0000-0000-00000000000b');
insert into public.cr_submissions(post_id, body, turned_in, grade) values (current_setting('test.post')::uuid, 'my work', true, 50);
select pg_temp.check((select grade is null and submitted_at is not null from public.cr_submissions), 'student cannot set grade on insert');
update public.cr_submissions set grade = 50, feedback = 'perfect';
select pg_temp.check((select grade is null and feedback is null from public.cr_submissions), 'student cannot grade on update');
-- teacher grades; can't rewrite the student's work
select pg_temp.as_user('00000000-0000-0000-0000-00000000000a');
update public.cr_submissions set grade = 44, feedback = 'Good', body = 'teacher edit';
select pg_temp.check((select grade = 44 and returned_at is not null and body = 'my work' from public.cr_submissions), 'teacher grades, body untouched');
-- outsider sees no submissions, posts or comments
select pg_temp.as_user('00000000-0000-0000-0000-00000000000c');
select pg_temp.check((select count(*) from public.cr_submissions) + (select count(*) from public.cr_posts) = 0, 'outsider sees no class data');
-- attendance: teacher only
select pg_temp.as_user('00000000-0000-0000-0000-00000000000a');
insert into public.cr_attendance(class_id, student, status) values (current_setting('test.class')::uuid, '00000000-0000-0000-0000-00000000000b', 'present');
select pg_temp.as_user('00000000-0000-0000-0000-00000000000b');
select pg_temp.check((select count(*) from public.cr_attendance) = 1, 'student sees own attendance');
do $$ begin
  update public.cr_attendance set status = 'excused';
  if (select status from public.cr_attendance) <> 'present' then raise exception 'FAILED: student changed attendance'; end if;
end $$;
-- forums: open board, class board, locked thread, moderation guard
select pg_temp.as_user('00000000-0000-0000-0000-00000000000a');
insert into public.fr_boards(name) values ('Help');
insert into public.fr_boards(name, class_id) values ('Bio Q&A', current_setting('test.class')::uuid);
select pg_temp.as_user('00000000-0000-0000-0000-00000000000c');
select pg_temp.check((select count(*) from public.fr_boards) = 1, 'outsider sees only the open board');
insert into public.fr_threads(board_id, title, body) select id, 'Hi', 'hello' from public.fr_boards;
update public.fr_threads set pinned = true;
select pg_temp.check((select not pinned from public.fr_threads), 'non-moderator cannot pin');
select pg_temp.as_user('00000000-0000-0000-0000-00000000000a');
update public.fr_threads set locked = true;
select pg_temp.as_user('00000000-0000-0000-0000-00000000000c');
do $$ begin
  insert into public.fr_replies(thread_id, body) select id, 'late reply' from public.fr_threads;
  raise exception 'FAILED: replied to a locked thread';
exception when raise_exception then if sqlerrm like 'FAILED%' then raise; end if; end $$;
insert into public.fr_votes(thread_id) select id from public.fr_threads;
do $$ begin
  insert into public.fr_votes(thread_id) select id from public.fr_threads;
  raise exception 'FAILED: voted twice';
exception when unique_violation then null; end $$;
-- calendar: personal events are private, class events visible to members
select pg_temp.as_user('00000000-0000-0000-0000-00000000000a');
insert into public.cal_events(title, starts_at) values ('Dentist', now());
insert into public.cal_events(title, starts_at, class_id) values ('Field trip', now(), current_setting('test.class')::uuid);
select pg_temp.as_user('00000000-0000-0000-0000-00000000000b');
select pg_temp.check((select count(*) from public.cal_events) = 1 and (select title from public.cal_events) = 'Field trip', 'student sees class event only');
do $$ begin
  insert into public.cal_events(title, starts_at, class_id) values ('fake', now(), current_setting('test.class')::uuid);
  raise exception 'FAILED: student added a class event';
exception when insufficient_privilege then null; end $$;
-- student leaves; teacher removal and add by email
delete from public.cr_members where user_id = auth.uid();
select pg_temp.check((select count(*) from public.cr_classes) = 0, 'student left');
select pg_temp.as_user('00000000-0000-0000-0000-00000000000a');
select public.cr_add_member(current_setting('test.class')::uuid, 'student@example.test', 'student');
select pg_temp.check((select count(*) from public.cr_members) = 2, 'teacher added student by email');
select pg_temp.as_user('00000000-0000-0000-0000-00000000000c');
do $$ begin
  perform public.cr_add_member(current_setting('test.class')::uuid, 'outsider@example.test', 'teacher');
  raise exception 'FAILED: outsider added themself';
exception when raise_exception then if sqlerrm like 'FAILED%' then raise; end if; end $$;
-- v4: codes keep until every code has been used, then all are reshuffled
reset role;
select pg_temp.check((select code ~ '^[A-HJ-NP-Z2-9]{4}$' from public.cr_classes where id = current_setting('test.class')::uuid), 'class code is 4 characters');
update public.cr_classes set code_at = now() - interval '25 hours' where id = current_setting('test.class')::uuid;
delete from public.cr_members where user_id = '00000000-0000-0000-0000-00000000000c';
set role authenticated;
select pg_temp.as_user('00000000-0000-0000-0000-00000000000c');
do $$ begin perform public.cr_code(current_setting('test.class')::uuid); raise exception 'FAILED: a non-teacher got the code';
exception when insufficient_privilege then null; end $$;
select pg_temp.check(public.cr_join(current_setting('test.code')) is not null, 'a code still joins after a day');
select pg_temp.as_user('00000000-0000-0000-0000-00000000000a');
select pg_temp.check(public.cr_code(current_setting('test.class')::uuid) = current_setting('test.code'), 'code does not change by itself');
reset role;
select pg_temp.check((select count(distinct k) = 3000 from (select public.cr_gen_code() k from generate_series(1, 3000)) x), '3000 codes in a row are all different');
update public.cr_code_state set next = 1048575;
select set_config('test.epoch', (select epoch::text from public.cr_code_state), false);
select public.cr_gen_code(); select public.cr_gen_code();
select pg_temp.check((select epoch from public.cr_code_state) = current_setting('test.epoch')::int + 1, 'codes reshuffle once all are used');
select pg_temp.check((select bool_and(code ~ '^[A-HJ-NP-Z2-9]{4}$') and count(distinct code) = count(*) from public.cr_classes), 'reshuffled class codes are valid and distinct');
select pg_temp.check((select code from public.cr_classes where id = current_setting('test.class')::uuid) <> current_setting('test.code') or (select count(*) from public.cr_classes) = 1, 'reshuffle reissues class codes');
set role authenticated;
select pg_temp.as_user('00000000-0000-0000-0000-00000000000c');
do $$ declare i int; begin   -- guessing is limited
  for i in 1..20 loop perform public.cr_join('ZZZZ'); end loop;
  begin perform public.cr_join('ZZZZ'); raise exception 'FAILED: unlimited code guesses'; exception when sqlstate '53400' then null; end;
end $$;
reset role;
select 'classroom tests ok';
