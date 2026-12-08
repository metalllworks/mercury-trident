-- psql -v ON_ERROR_STOP=1 -f supabase_stub.sql -f ../schema.sql -f ../signup.sql -f ../suite.sql -f suite_test.sql
select public.cinnabar_signup_user('alice', 'pw-alice-11', 'Alice', 'student');
select public.cinnabar_signup_user('bob', 'pw-bob-111', 'Bob', 'student');
select public.cinnabar_signup_user('carol', 'pw-carol-11', 'Carol', 'work');
create or replace function pg_temp.uid(e text) returns uuid language sql as $$ select id from auth.users where email = e || '@users.cinnabar.invalid' $$;
create or replace function pg_temp.as_user(e text) returns void language plpgsql as $$ begin perform set_config('request.jwt.claims', json_build_object('sub', pg_temp.uid(e), 'email', e || '@users.cinnabar.invalid')::text, false); end $$;
create or replace function pg_temp.check(ok boolean, what text) returns void language plpgsql as $$ begin if not coalesce(ok, false) then raise exception 'FAILED: %', what; end if; end $$;
grant select on auth.users to authenticated;  -- only so pg_temp.uid() works while acting as a user
select pg_temp.check(public.cb_user_id('Bob') = pg_temp.uid('bob'), 'username lookup ignores case');
select pg_temp.check(public.cb_username(pg_temp.uid('bob')) = 'bob', 'id to username');
set role authenticated;

-- ── Mail ──
select pg_temp.as_user('alice');
insert into public.files (id, kind, title, owner) values ('00000000-0000-0000-0000-0000000000f1', 'doc', 'Essay', pg_temp.uid('alice'));
select set_config('t.m1', public.ml_send(array['bob'], '{}', array['carol'], 'Hi', 'Hello Bob', null,
  '[{"id":"00000000-0000-0000-0000-0000000000f1","title":"Essay","kind":"doc"}]'::jsonb)::text, false);
select pg_temp.check((select folder from public.ml_boxes where message_id = current_setting('t.m1')::uuid) = 'sent', 'sender has it in Sent');
do $$ begin perform public.ml_send(array['nobody-here'], '{}', '{}', 'x', 'y'); raise exception 'FAILED: sent to unknown user';
exception when raise_exception then if sqlerrm not like 'No Cinnabar account%' then raise; end if; end $$;
do $$ begin perform public.ml_send('{}', '{}', '{}', 'x', 'y'); raise exception 'FAILED: sent to nobody';
exception when raise_exception then if sqlerrm like 'FAILED%' then raise; end if; end $$;
do $$ begin insert into public.ml_messages (thread_id, sender) values (gen_random_uuid(), auth.uid()); raise exception 'FAILED: wrote ml_messages directly';
exception when insufficient_privilege then null; end $$;

select pg_temp.as_user('bob');
select pg_temp.check((select count(*) from public.ml_boxes where folder = 'inbox') = 1, 'bob got it in Inbox');
select pg_temp.check((select body from public.ml_messages where id = current_setting('t.m1')::uuid) = 'Hello Bob', 'bob reads it');
select pg_temp.check((select count(*) from public.ml_recipients where message_id = current_setting('t.m1')::uuid) = 1, 'bob does not see the bcc');
select pg_temp.check(public.can_access('00000000-0000-0000-0000-0000000000f1', 'view'), 'attachment shared with bob');
update public.ml_boxes set read = true, starred = true, labels = '{School}' where message_id = current_setting('t.m1')::uuid;
do $$ begin update public.ml_boxes set folder = 'sent' where message_id = current_setting('t.m1')::uuid; raise exception 'FAILED: moved to Sent';
exception when raise_exception then if sqlerrm like 'FAILED%' then raise; end if; end $$;
select set_config('t.m2', public.ml_send(array['alice'], '{}', '{}', 'Re: Hi', 'Hi Alice', current_setting('t.m1')::uuid)::text, false);
select pg_temp.check((select thread_id from public.ml_messages where id = current_setting('t.m2')::uuid) = current_setting('t.m1')::uuid, 'reply joins the thread');

select pg_temp.as_user('carol');
select pg_temp.check((select count(*) from public.ml_recipients where message_id = current_setting('t.m1')::uuid) = 2, 'bcc sees themself');
select pg_temp.check((select count(*) from public.ml_messages) = 1, 'carol does not see bob''s reply');
insert into public.ml_blocks (blocked) values (pg_temp.uid('alice'));
insert into public.ml_settings (vacation_on, vacation_body) values (true, 'Away this week');

select pg_temp.as_user('alice');
select pg_temp.check((select count(*) from public.ml_recipients where message_id = current_setting('t.m1')::uuid) = 2, 'sender sees the bcc');
select public.ml_send(array['carol'], '{}', '{}', 'Again', 'Hi Carol');
select pg_temp.check((select count(*) from public.ml_messages where body = 'Away this week') = 1, 'out of office reply arrives');
select public.ml_send(array['carol'], '{}', '{}', 'Again 2', 'Hi Carol');
select pg_temp.check((select count(*) from public.ml_messages where body = 'Away this week') = 1, 'out of office only once a day');
insert into public.ml_drafts (to_list, subject) values ('bob', 'draft');
select pg_temp.as_user('bob');
select pg_temp.check((select count(*) from public.ml_drafts) = 0, 'drafts are private');
select pg_temp.as_user('carol');
select pg_temp.check((select count(*) from public.ml_boxes b join public.ml_messages m on m.id = b.message_id where m.subject = 'Again' and b.folder = 'spam') = 1, 'blocked sender goes to Spam');

-- ── Meet ──
select pg_temp.as_user('alice');
insert into public.mt_rooms (code, title) values ('abc-defg-hij', 'Study');
insert into public.mt_participants (code, peer) values ('abc-defg-hij', '00000000-0000-0000-0000-0000000000a1');
select pg_temp.as_user('bob');
do $$ begin insert into public.mt_signals (code, from_peer, to_peer, to_user, kind, payload)
  values ('abc-defg-hij', '00000000-0000-0000-0000-0000000000b1', '00000000-0000-0000-0000-0000000000a1', pg_temp.uid('alice'), 'offer', '{}');
  raise exception 'FAILED: signalled without joining'; exception when insufficient_privilege then null; end $$;
select pg_temp.check((select count(*) from public.mt_participants) = 0, 'outsider sees nobody');
insert into public.mt_participants (code, peer) values ('abc-defg-hij', '00000000-0000-0000-0000-0000000000b1');
select pg_temp.check((select count(*) from public.mt_participants) = 2, 'joined, sees both');
insert into public.mt_signals (code, from_peer, to_peer, to_user, kind, payload)
  values ('abc-defg-hij', '00000000-0000-0000-0000-0000000000b1', '00000000-0000-0000-0000-0000000000a1', pg_temp.uid('alice'), 'offer', '{"sdp":"x"}');
insert into public.mt_chat (code, body) values ('abc-defg-hij', 'hello');
do $$ begin perform public.mt_mute('abc-defg-hij', '00000000-0000-0000-0000-0000000000a1'); raise exception 'FAILED: guest muted host';
exception when insufficient_privilege then null; end $$;
select pg_temp.as_user('carol');
select pg_temp.check((select count(*) from public.mt_signals) = 0 and (select count(*) from public.mt_chat) = 0, 'carol sees no signals or chat');
select pg_temp.as_user('alice');
select pg_temp.check((select count(*) from public.mt_signals) = 1, 'alice gets the offer');
select public.mt_mute('abc-defg-hij', '00000000-0000-0000-0000-0000000000b1');
update public.mt_rooms set locked = true where code = 'abc-defg-hij';
select pg_temp.as_user('carol');
do $$ begin insert into public.mt_participants (code, peer) values ('abc-defg-hij', '00000000-0000-0000-0000-0000000000c1'); raise exception 'FAILED: joined a locked room';
exception when insufficient_privilege then null; end $$;

-- ── Chat ──
select pg_temp.as_user('alice');
select set_config('t.dm', public.ch_dm('bob')::text, false);
select pg_temp.check(public.ch_dm('BOB')::text = current_setting('t.dm'), 'one DM per pair');
insert into public.ch_messages (space_id, body) values (current_setting('t.dm')::uuid, 'yo');
select set_config('t.sp', public.ch_new_space('Project', array['bob'])::text, false);
select pg_temp.as_user('bob');
select pg_temp.check((select count(*) from public.ch_messages) = 1, 'bob reads the DM');
insert into public.ch_reactions (message_id, emoji) select id, '👍' from public.ch_messages;
do $$ begin perform public.ch_add(current_setting('t.sp')::uuid, 'carol'); raise exception 'FAILED: member added people';
exception when insufficient_privilege then null; end $$;
select pg_temp.as_user('carol');
select pg_temp.check((select count(*) from public.ch_spaces) = 0 and (select count(*) from public.ch_messages) = 0, 'carol sees no chats');
do $$ begin insert into public.ch_messages (space_id, body) values (current_setting('t.dm')::uuid, 'sneak'); raise exception 'FAILED: posted into a DM';
exception when insufficient_privilege then null; end $$;

-- ── Keep, Tasks, Contacts ──
select pg_temp.as_user('alice');
insert into public.kp_notes (id, title, items) values ('00000000-0000-0000-0000-0000000000e1', 'Groceries', '[{"t":"milk","done":false}]');
select public.kp_share('00000000-0000-0000-0000-0000000000e1', 'bob');
insert into public.tk_lists (id, title) values ('00000000-0000-0000-0000-0000000000d1', 'My tasks');
insert into public.tk_tasks (list_id, title, due) values ('00000000-0000-0000-0000-0000000000d1', 'Essay', current_date + 2);
insert into public.ct_contacts (name, username) values ('Bob B', 'bob');
select pg_temp.check((select user_id from public.ct_contacts) = pg_temp.uid('bob'), 'contact links to the account');
select pg_temp.as_user('bob');
update public.kp_notes set items = '[{"t":"milk","done":true}]' where id = '00000000-0000-0000-0000-0000000000e1';
select pg_temp.check((select count(*) from public.kp_notes) = 1, 'collaborator sees the note');
delete from public.kp_notes;
select pg_temp.check((select count(*) from public.kp_notes) = 1, 'collaborator can''t delete it');
select pg_temp.check((select count(*) from public.tk_tasks) = 0 and (select count(*) from public.ct_contacts) = 0, 'tasks and contacts are private');
do $$ begin insert into public.tk_tasks (list_id, title) values ('00000000-0000-0000-0000-0000000000d1', 'x'); raise exception 'FAILED: wrote into someone''s list';
exception when insufficient_privilege then null; end $$;
reset role;
select 'tests ok';
