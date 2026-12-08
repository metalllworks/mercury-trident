-- ============================================================================
-- Cesium — question sets, assignments, attempts, grades, teams, live sessions
-- ============================================================================

-- ---------------------------------------------------------------------------
-- Question sets
-- ---------------------------------------------------------------------------
create table public.question_sets (
  id             uuid primary key default gen_random_uuid(),
  owner_id       uuid not null references public.profiles(id) on delete cascade,
  title          text not null check (char_length(trim(title)) between 1 and 80),
  description    text not null default '' check (char_length(description) <= 500),
  subject        text not null default '' check (char_length(subject) <= 40),
  color          text not null default '#6440c8' check (color ~ '^#[0-9a-fA-F]{6}$'),
  is_public      boolean not null default false,
  question_count integer not null default 0,
  source_set_id  uuid references public.question_sets(id) on delete set null,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now()
);
create index question_sets_owner_idx on public.question_sets (owner_id);
create index question_sets_public_idx on public.question_sets (is_public) where is_public;
alter table public.question_sets enable row level security;
create trigger question_sets_touch before update on public.question_sets
  for each row execute function public.touch_updated_at();

create table public.questions (
  id          uuid primary key default gen_random_uuid(),
  set_id      uuid not null references public.question_sets(id) on delete cascade,
  position    integer not null default 0,
  kind        text not null check (kind in ('mc','tf','typed')),
  prompt      text not null check (char_length(trim(prompt)) between 1 and 500),
  image_url   text check (image_url is null or char_length(image_url) <= 1000),
  choices     text[] not null default '{}',
  time_limit  integer not null default 20 check (time_limit between 5 and 300),
  created_at  timestamptz not null default now(),
  check (
    (kind = 'mc' and array_length(choices, 1) between 2 and 6) or
    (kind = 'tf' and choices = array['True','False']) or
    (kind = 'typed' and coalesce(array_length(choices, 1), 0) = 0)
  )
);
create index questions_set_idx on public.questions (set_id, position);
alter table public.questions enable row level security;

-- Answer keys live in their own table so students can never select them.
create table public.question_keys (
  question_id      uuid primary key references public.questions(id) on delete cascade,
  set_id           uuid not null references public.question_sets(id) on delete cascade,
  correct_choices  integer[] not null default '{}',
  accepted_answers text[] not null default '{}',
  explanation      text not null default '' check (char_length(explanation) <= 500)
);
create index question_keys_set_idx on public.question_keys (set_id);
alter table public.question_keys enable row level security;

create or replace function public.question_keys_validate()
returns trigger language plpgsql security definer set search_path = '' as $$
declare v_q public.questions;
begin
  select * into v_q from public.questions where id = new.question_id;
  if not found then raise exception 'Question not found'; end if;
  new.set_id := v_q.set_id;
  if v_q.kind in ('mc','tf') then
    if coalesce(array_length(new.correct_choices, 1), 0) = 0 then
      raise exception 'Pick at least one correct answer' using errcode = 'P0001';
    end if;
    if exists (select 1 from unnest(new.correct_choices) c where c < 0 or c >= array_length(v_q.choices, 1)) then
      raise exception 'Correct answer index out of range' using errcode = 'P0001';
    end if;
    new.accepted_answers := '{}';
  else
    new.accepted_answers := coalesce(
      (select array_agg(distinct trim(a)) from unnest(new.accepted_answers) a where trim(a) <> ''), '{}');
    if coalesce(array_length(new.accepted_answers, 1), 0) = 0 then
      raise exception 'Typed questions need at least one accepted answer' using errcode = 'P0001';
    end if;
    new.correct_choices := '{}';
  end if;
  return new;
end;
$$;
create trigger question_keys_validate before insert or update on public.question_keys
  for each row execute function public.question_keys_validate();

create or replace function public.refresh_set_question_count()
returns trigger language plpgsql security definer set search_path = '' as $$
declare v_set uuid := coalesce(new.set_id, old.set_id);
begin
  update public.question_sets
     set question_count = (select count(*) from public.questions where set_id = v_set),
         updated_at = now()
   where id = v_set;
  return null;
end;
$$;
create trigger questions_count after insert or delete on public.questions
  for each row execute function public.refresh_set_question_count();

-- ---------------------------------------------------------------------------
-- Assignments (classwork). Every assignment is a game.
-- ---------------------------------------------------------------------------
create table public.assignments (
  id              uuid primary key default gen_random_uuid(),
  class_id        uuid not null references public.classes(id) on delete cascade,
  created_by      uuid not null references public.profiles(id) on delete cascade,
  set_id          uuid references public.question_sets(id) on delete restrict,
  title           text not null check (char_length(trim(title)) between 1 and 100),
  instructions    text not null default '' check (char_length(instructions) <= 2000),
  play_type       text not null check (play_type in ('solo','team','live')),
  mode            text not null check (char_length(mode) between 1 and 32),
  category_id     uuid references public.grade_categories(id) on delete set null,
  points_possible numeric(7,2) not null default 100 check (points_possible >= 0 and points_possible <= 10000),
  is_graded       boolean not null default true,
  open_at         timestamptz,
  due_at          timestamptz,
  max_attempts    integer check (max_attempts is null or max_attempts between 1 and 100),
  settings        jsonb not null default '{}'::jsonb,
  status          text not null default 'published' check (status in ('draft','published')),
  live_session_id uuid,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  check (due_at is null or open_at is null or due_at > open_at)
);
create index assignments_class_idx on public.assignments (class_id, due_at);
create index assignments_set_idx on public.assignments (set_id);
alter table public.assignments enable row level security;
create trigger assignments_touch before update on public.assignments
  for each row execute function public.touch_updated_at();

create or replace function public.is_assignment_open(a public.assignments)
returns boolean language sql stable as $$
  select a.status = 'published' and (a.open_at is null or a.open_at <= now());
$$;

-- Can the current user read questions of this set?
create or replace function public.can_view_set(p_set uuid)
returns boolean language sql stable security definer set search_path = '' as $$
  select exists (
      select 1 from public.question_sets s
       where s.id = p_set
         and (s.owner_id = (select auth.uid()) or (s.is_public and public.is_teacher()))
    )
    or exists (
      select 1 from public.assignments a
        join public.class_members m on m.class_id = a.class_id and m.user_id = (select auth.uid())
       where a.set_id = p_set and a.status = 'published' and a.play_type in ('solo','team')
         and (a.open_at is null or a.open_at <= now())
    )
    or exists (
      select 1 from public.assignments a
        join public.classes c on c.id = a.class_id and c.teacher_id = (select auth.uid())
       where a.set_id = p_set
    );
$$;

create or replace function public.owns_set(p_set uuid)
returns boolean language sql stable security definer set search_path = '' as $$
  select exists (select 1 from public.question_sets where id = p_set and owner_id = (select auth.uid()));
$$;

create or replace function public.can_view_set_keys(p_set uuid)
returns boolean language sql stable security definer set search_path = '' as $$
  select exists (
    select 1 from public.question_sets s
     where s.id = p_set
       and (s.owner_id = (select auth.uid()) or (s.is_public and public.is_teacher()))
  );
$$;

create policy "sets: read" on public.question_sets
  for select to authenticated using (
    owner_id = (select auth.uid()) or (is_public and public.is_teacher()) or public.can_view_set(id));
create policy "sets: teacher inserts own" on public.question_sets
  for insert to authenticated with check (owner_id = (select auth.uid()) and public.is_teacher());
create policy "sets: owner updates" on public.question_sets
  for update to authenticated using (owner_id = (select auth.uid())) with check (owner_id = (select auth.uid()));
create policy "sets: owner deletes" on public.question_sets
  for delete to authenticated using (owner_id = (select auth.uid()));
revoke update on public.question_sets from anon, authenticated;
grant update (title, description, subject, color, is_public) on public.question_sets to authenticated;

create policy "questions: read" on public.questions
  for select to authenticated using (public.can_view_set(set_id));
create policy "questions: owner writes" on public.questions
  for all to authenticated using (public.owns_set(set_id)) with check (public.owns_set(set_id));

create policy "keys: owner or teacher for public sets" on public.question_keys
  for select to authenticated using (public.can_view_set_keys(set_id));
create policy "keys: owner writes" on public.question_keys
  for all to authenticated using (public.owns_set(set_id)) with check (public.owns_set(set_id));

create policy "assignments: class reads" on public.assignments
  for select to authenticated using (
    public.is_class_teacher(class_id) or (status = 'published' and public.is_class_student(class_id)));
create policy "assignments: teacher inserts" on public.assignments
  for insert to authenticated with check (
    public.is_class_teacher(class_id) and created_by = (select auth.uid())
    and (set_id is null or public.owns_set(set_id)));
create policy "assignments: teacher updates" on public.assignments
  for update to authenticated
  using (public.is_class_teacher(class_id))
  with check (public.is_class_teacher(class_id) and (set_id is null or public.owns_set(set_id)));
create policy "assignments: teacher deletes" on public.assignments
  for delete to authenticated using (public.is_class_teacher(class_id));

-- Copy any readable set into the caller's library (used before assigning someone else's public set)
create or replace function public.copy_set(p_set uuid)
returns public.question_sets
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_src public.question_sets;
  v_new public.question_sets;
  v_q   record;
  v_qid uuid;
begin
  if not public.is_teacher() then raise exception 'Only teachers can copy sets' using errcode = '42501'; end if;
  select * into v_src from public.question_sets where id = p_set;
  if not found or not public.can_view_set_keys(p_set) then
    raise exception 'Set not found' using errcode = 'P0002';
  end if;
  insert into public.question_sets (owner_id, title, description, subject, color, is_public, source_set_id)
  values ((select auth.uid()), left(v_src.title, 80), v_src.description, v_src.subject, v_src.color, false, v_src.id)
  returning * into v_new;
  for v_q in
    select q.*, k.correct_choices, k.accepted_answers, k.explanation
      from public.questions q left join public.question_keys k on k.question_id = q.id
     where q.set_id = p_set order by q.position
  loop
    insert into public.questions (set_id, position, kind, prompt, image_url, choices, time_limit)
    values (v_new.id, v_q.position, v_q.kind, v_q.prompt, v_q.image_url, v_q.choices, v_q.time_limit)
    returning id into v_qid;
    insert into public.question_keys (question_id, set_id, correct_choices, accepted_answers, explanation)
    values (v_qid, v_new.id, coalesce(v_q.correct_choices, '{}'), coalesce(v_q.accepted_answers, '{}'), coalesce(v_q.explanation, ''));
  end loop;
  select * into v_new from public.question_sets where id = v_new.id;
  return v_new;
end;
$$;

-- Atomically replace all questions in a set (used by the set builder's Save).
-- p_questions: [{kind, prompt, image_url, choices[], time_limit, correct_choices[], accepted_answers[], explanation}]
create or replace function public.save_set_questions(p_set uuid, p_questions jsonb)
returns integer
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_q   jsonb;
  v_pos integer := 0;
  v_qid uuid;
begin
  if not public.owns_set(p_set) then raise exception 'Not your set' using errcode = '42501'; end if;
  if jsonb_typeof(p_questions) <> 'array' then raise exception 'Questions must be an array'; end if;
  if jsonb_array_length(p_questions) > 300 then
    raise exception 'A set can have at most 300 questions' using errcode = 'P0001';
  end if;
  delete from public.questions where set_id = p_set;
  for v_q in select * from jsonb_array_elements(p_questions) loop
    insert into public.questions (set_id, position, kind, prompt, image_url, choices, time_limit)
    values (
      p_set, v_pos, v_q->>'kind', trim(v_q->>'prompt'), nullif(trim(coalesce(v_q->>'image_url','')), ''),
      coalesce((select array_agg(trim(x)) from jsonb_array_elements_text(coalesce(v_q->'choices','[]'::jsonb)) x), '{}'),
      coalesce((v_q->>'time_limit')::int, 20))
    returning id into v_qid;
    insert into public.question_keys (question_id, set_id, correct_choices, accepted_answers, explanation)
    values (
      v_qid, p_set,
      coalesce((select array_agg(x::int) from jsonb_array_elements_text(coalesce(v_q->'correct_choices','[]'::jsonb)) x), '{}'),
      coalesce((select array_agg(x) from jsonb_array_elements_text(coalesce(v_q->'accepted_answers','[]'::jsonb)) x), '{}'),
      left(coalesce(v_q->>'explanation', ''), 500));
    v_pos := v_pos + 1;
  end loop;
  update public.question_sets set updated_at = now() where id = p_set;
  return v_pos;
end;
$$;

-- ---------------------------------------------------------------------------
-- Teams (Team Play)
-- ---------------------------------------------------------------------------
create table public.teams (
  id            uuid primary key default gen_random_uuid(),
  assignment_id uuid not null references public.assignments(id) on delete cascade,
  name          text not null,
  color         text not null,
  position      integer not null default 0,
  score         bigint not null default 0
);
create index teams_assignment_idx on public.teams (assignment_id);
alter table public.teams enable row level security;

create table public.team_members (
  assignment_id uuid not null references public.assignments(id) on delete cascade,
  team_id       uuid not null references public.teams(id) on delete cascade,
  user_id       uuid not null references public.profiles(id) on delete cascade,
  primary key (assignment_id, user_id)
);
create index team_members_team_idx on public.team_members (team_id);
alter table public.team_members enable row level security;

create table public.team_tiles (
  assignment_id uuid not null references public.assignments(id) on delete cascade,
  tile          integer not null check (tile >= 0 and tile < 400),
  team_id       uuid not null references public.teams(id) on delete cascade,
  claimed_by    uuid references public.profiles(id) on delete set null,
  claimed_at    timestamptz not null default now(),
  primary key (assignment_id, tile)
);
alter table public.team_tiles enable row level security;

create table public.team_events (
  id             bigint generated always as identity primary key,
  assignment_id  uuid not null references public.assignments(id) on delete cascade,
  team_id        uuid not null references public.teams(id) on delete cascade,
  user_id        uuid references public.profiles(id) on delete set null,
  kind           text not null,
  amount         bigint not null default 0,
  target_team_id uuid references public.teams(id) on delete set null,
  created_at     timestamptz not null default now()
);
create index team_events_assignment_idx on public.team_events (assignment_id, created_at desc);
alter table public.team_events enable row level security;

create or replace function public.can_access_assignment(p_assignment uuid)
returns boolean language sql stable security definer set search_path = '' as $$
  select exists (select 1 from public.assignments a where a.id = p_assignment and public.can_access_class(a.class_id));
$$;

create policy "teams: class reads" on public.teams for select to authenticated
  using (public.can_access_assignment(assignment_id));
create policy "team_members: class reads" on public.team_members for select to authenticated
  using (public.can_access_assignment(assignment_id));
create policy "team_tiles: class reads" on public.team_tiles for select to authenticated
  using (public.can_access_assignment(assignment_id));
create policy "team_events: class reads" on public.team_events for select to authenticated
  using (public.can_access_assignment(assignment_id));
revoke insert, update, delete on public.teams, public.team_members, public.team_tiles, public.team_events
  from anon, authenticated;

-- Creates balanced teams the first time, and places any not-yet-placed students on the smallest team.
create or replace function public._ensure_teams(p_assignment uuid)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_a       public.assignments;
  v_count   integer;
  v_members integer;
  v_names   constant text[] := array['Proton','Neutron','Electron','Photon','Quark','Gluon','Muon','Boson'];
  v_colors  constant text[] := array['#7b4dff','#e0457b','#21a89a','#f08a24','#3b7dd8','#c8404f','#4c9a2a','#b8860b'];
  v_user    uuid;
  v_team    uuid;
  i         integer;
begin
  select * into v_a from public.assignments where id = p_assignment for update;
  if not found or v_a.play_type <> 'team' then return; end if;

  if not exists (select 1 from public.teams where assignment_id = p_assignment) then
    select count(*) into v_members from public.class_members where class_id = v_a.class_id;
    v_count := coalesce(nullif(v_a.settings->>'team_count', '')::int, 0);
    if v_count <= 0 then
      v_count := greatest(2, least(8, ceil(v_members / 4.0)::int));
    end if;
    v_count := greatest(2, least(8, v_count));
    for i in 1..v_count loop
      insert into public.teams (assignment_id, name, color, position)
      values (p_assignment, 'Team ' || v_names[i], v_colors[i], i - 1);
    end loop;
  end if;

  -- Place every unplaced student (random order) on the currently smallest team.
  for v_user in
    select m.user_id from public.class_members m
     where m.class_id = v_a.class_id
       and not exists (select 1 from public.team_members tm where tm.assignment_id = p_assignment and tm.user_id = m.user_id)
     order by random()
  loop
    select t.id into v_team
      from public.teams t
      left join public.team_members tm on tm.team_id = t.id
     where t.assignment_id = p_assignment
     group by t.id, t.position
     order by count(tm.user_id), random()
     limit 1;
    insert into public.team_members (assignment_id, team_id, user_id) values (p_assignment, v_team, v_user);
  end loop;
end;
$$;
revoke execute on function public._ensure_teams(uuid) from public, anon, authenticated;

-- ---------------------------------------------------------------------------
-- Attempts (solo & team play) and answers
-- ---------------------------------------------------------------------------
create table public.attempts (
  id             uuid primary key default gen_random_uuid(),
  assignment_id  uuid not null references public.assignments(id) on delete cascade,
  user_id        uuid not null references public.profiles(id) on delete cascade,
  team_id        uuid references public.teams(id) on delete set null,
  status         text not null default 'in_progress' check (status in ('in_progress','submitted')),
  question_order uuid[] not null default '{}',
  answered_count integer not null default 0,   -- distinct questions answered
  correct_count  integer not null default 0,   -- distinct questions correct on first try
  total_answers  integer not null default 0,
  total_correct  integer not null default 0,
  credits        integer not null default 0,   -- team-mode action credits
  game_score     bigint not null default 0,
  percent        numeric(5,2),
  coins_awarded  integer not null default 0,
  is_late        boolean not null default false,
  last_answer_at timestamptz,
  started_at     timestamptz not null default now(),
  submitted_at   timestamptz
);
create index attempts_assignment_idx on public.attempts (assignment_id, user_id);
create index attempts_user_idx on public.attempts (user_id, started_at desc);
create unique index attempts_one_open_idx on public.attempts (assignment_id, user_id) where status = 'in_progress';
alter table public.attempts enable row level security;

create table public.attempt_answers (
  id          bigint generated always as identity primary key,
  attempt_id  uuid not null references public.attempts(id) on delete cascade,
  question_id uuid not null references public.questions(id) on delete cascade,
  response    jsonb not null,
  is_correct  boolean not null,
  is_first    boolean not null,
  answered_at timestamptz not null default now()
);
create index attempt_answers_attempt_idx on public.attempt_answers (attempt_id, question_id);
alter table public.attempt_answers enable row level security;

create policy "attempts: own or class teacher" on public.attempts for select to authenticated
  using (user_id = (select auth.uid()) or exists (
    select 1 from public.assignments a where a.id = assignment_id and public.is_class_teacher(a.class_id)));
create policy "attempt_answers: own or class teacher" on public.attempt_answers for select to authenticated
  using (exists (
    select 1 from public.attempts t join public.assignments a on a.id = t.assignment_id
     where t.id = attempt_id and (t.user_id = (select auth.uid()) or public.is_class_teacher(a.class_id))));
revoke insert, update, delete on public.attempts, public.attempt_answers from anon, authenticated;

-- ---------------------------------------------------------------------------
-- Grades (Skyward-style gradebook cells)
-- ---------------------------------------------------------------------------
create table public.grades (
  assignment_id uuid not null references public.assignments(id) on delete cascade,
  student_id    uuid not null references public.profiles(id) on delete cascade,
  points        numeric(7,2) check (points is null or (points >= 0 and points <= 100000)),
  status        text check (status in ('missing','late','excused','incomplete')),
  is_override   boolean not null default false,
  comment       text not null default '' check (char_length(comment) <= 500),
  updated_by    uuid references public.profiles(id) on delete set null,
  updated_at    timestamptz not null default now(),
  primary key (assignment_id, student_id)
);
create index grades_student_idx on public.grades (student_id);
alter table public.grades enable row level security;

create policy "grades: student reads own, teacher reads class" on public.grades for select to authenticated
  using (student_id = (select auth.uid()) or exists (
    select 1 from public.assignments a where a.id = assignment_id and public.is_class_teacher(a.class_id)));
create policy "grades: teacher inserts" on public.grades for insert to authenticated
  with check (exists (select 1 from public.assignments a where a.id = assignment_id and public.is_class_teacher(a.class_id))
              and exists (select 1 from public.assignments a join public.class_members m on m.class_id = a.class_id
                           where a.id = assignment_id and m.user_id = student_id));
create policy "grades: teacher updates" on public.grades for update to authenticated
  using (exists (select 1 from public.assignments a where a.id = assignment_id and public.is_class_teacher(a.class_id)))
  with check (exists (select 1 from public.assignments a where a.id = assignment_id and public.is_class_teacher(a.class_id)));
create policy "grades: teacher deletes" on public.grades for delete to authenticated
  using (exists (select 1 from public.assignments a where a.id = assignment_id and public.is_class_teacher(a.class_id)));

create or replace function public.grades_stamp()
returns trigger language plpgsql security definer set search_path = '' as $$
begin
  new.updated_at := now();
  if (select auth.uid()) is not null then
    new.updated_by := (select auth.uid());
  end if;
  return new;
end;
$$;
create trigger grades_stamp before insert or update on public.grades
  for each row execute function public.grades_stamp();

-- ---------------------------------------------------------------------------
-- Live sessions (host-run realtime games)
-- ---------------------------------------------------------------------------
create table public.live_sessions (
  id            uuid primary key default gen_random_uuid(),
  class_id      uuid not null references public.classes(id) on delete cascade,
  host_id       uuid not null references public.profiles(id) on delete cascade,
  set_id        uuid references public.question_sets(id) on delete set null,
  assignment_id uuid references public.assignments(id) on delete set null,
  mode          text not null check (char_length(mode) between 1 and 32),
  title         text not null check (char_length(trim(title)) between 1 and 100),
  status        text not null default 'lobby' check (status in ('scheduled','lobby','running','ended','cancelled')),
  settings      jsonb not null default '{}'::jsonb,
  scheduled_for timestamptz,
  started_at    timestamptz,
  ended_at      timestamptz,
  created_at    timestamptz not null default now()
);
create index live_sessions_class_idx on public.live_sessions (class_id, status);
create unique index live_sessions_one_active_idx on public.live_sessions (class_id) where status in ('lobby','running');
alter table public.live_sessions enable row level security;

alter table public.assignments
  add constraint assignments_live_session_fk foreign key (live_session_id)
  references public.live_sessions(id) on delete set null;

create table public.live_results (
  session_id    uuid not null references public.live_sessions(id) on delete cascade,
  user_id       uuid not null references public.profiles(id) on delete cascade,
  rank          integer not null,
  score         bigint not null default 0,
  correct       integer not null default 0,
  answered      integer not null default 0,
  team          text,
  coins_awarded integer not null default 0,
  primary key (session_id, user_id)
);
alter table public.live_results enable row level security;

create policy "live_sessions: class reads" on public.live_sessions for select to authenticated
  using (public.can_access_class(class_id));
create policy "live_sessions: host updates" on public.live_sessions for update to authenticated
  using (host_id = (select auth.uid())) with check (host_id = (select auth.uid()));
create policy "live_sessions: host deletes unstarted" on public.live_sessions for delete to authenticated
  using (host_id = (select auth.uid()) and status in ('scheduled','cancelled'));
revoke insert, update on public.live_sessions from anon, authenticated;
grant update (status, title, settings, scheduled_for) on public.live_sessions to authenticated;

create policy "live_results: class reads" on public.live_results for select to authenticated
  using (exists (select 1 from public.live_sessions s where s.id = session_id and public.can_access_class(s.class_id)));
revoke insert, update, delete on public.live_results from anon, authenticated;

-- Enforce legal status transitions and stamp timestamps.
create or replace function public.live_sessions_transition()
returns trigger language plpgsql security definer set search_path = '' as $$
begin
  if new.status is distinct from old.status then
    if not (
      (old.status = 'scheduled' and new.status in ('lobby','cancelled')) or
      (old.status = 'lobby'     and new.status in ('running','cancelled')) or
      (old.status = 'running'   and new.status in ('ended','cancelled'))
    ) then
      raise exception 'Cannot move a live game from % to %', old.status, new.status using errcode = 'P0001';
    end if;
    if new.status = 'running' then new.started_at := now(); end if;
    if new.status in ('ended','cancelled') then new.ended_at := now(); end if;
  end if;
  if old.status in ('ended','cancelled') then
    raise exception 'This live game is over' using errcode = 'P0001';
  end if;
  return new;
end;
$$;
create trigger live_sessions_transition before update on public.live_sessions
  for each row execute function public.live_sessions_transition();
