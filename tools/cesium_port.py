#!/usr/bin/env python3
"""Builds Cinnabar's db/cesium.sql from Cesium's own setup SQL.

Cesium shares Cinnabar's Supabase project, so every Cesium table, view and function is renamed to ce_<name>
in the public schema (Cinnabar already owns profiles, handle_new_user, ...). The parts that only make sense on
Cesium's own project are cut: its auth.users triggers (Cinnabar owns sign-up), the "first account named metalworks
becomes admin" rule, test accounts with a shared password, and "delete my account" (a Cinnabar account holds Drive
files too, so Cesium only removes its own profile). Everything is then limited to edu accounts (profiles.edu).

Usage: tools/cesium_port.py  (reads vendor/cesium/supabase/cesium_setup.sql, writes the Cinnabar file)
"""
import re, sys, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "vendor/cesium/supabase/cesium_setup.sql"
OUT = ROOT / "vendor/quicksilver/cinnabar/db/cesium.sql"
BUCKETS = {"set-images": "ce-set-images", "class-banners": "ce-class-banners"}


def names(sql):
    return sorted(set(re.findall(r"create (?:or replace )?(?:table|function|view|type) public\.(\w+)", sql)), key=len, reverse=True)


def cut(sql, start, end, why):
    """Removes from the line containing `start` through the first line containing `end` after it."""
    i = sql.index(start); i = sql.rfind("\n", 0, i) + 1
    j = sql.index(end, i); j = sql.index("\n", j) + 1
    return sql[:i] + f"-- (removed for Cinnabar: {why})\n" + sql[j:]


def cut_function(sql, name, why):
    start = f"create or replace function public.{name}("
    i = sql.index(start); i = sql.rfind("\n", 0, i) + 1
    j = sql.index("$$;", sql.index("as $$", i) + 5) + 3; j = sql.index("\n", j) + 1
    out = sql[:i] + f"-- (removed for Cinnabar: {why})\n" + sql[j:]
    return re.sub(rf"^(revoke|grant) execute on function public\.{name}\(.*\n", "", out, flags=re.M)


def port(sql):
    assert sql.lstrip().startswith("-- Cesium") and "\ncommit;" in sql
    # ── cut what belongs to Cesium's own project ──
    sql = cut(sql, "create trigger on_auth_user_created", ";", "Cinnabar creates accounts; ce_enroll makes the Cesium profile")
    sql = cut_function(sql, "handle_new_user", "replaced by ce_enroll")
    sql = cut(sql, "create or replace function public.auto_confirm_email()", "update auth.users set email_confirmed_at", "Cinnabar's signup.sql confirms accounts")
    sql = cut(sql, "-- Reserved admin name", "and not exists (select 1 from public.profiles where is_admin);", "admin is granted by SQL, never by picking a name")
    for f in ("admin_create_test_users", "admin_delete_test_users"):
        sql = cut_function(sql, f, "no shared-password test accounts on a real Cinnabar server")
        sql = re.sub(rf"\s*'{f}\([^']*\)',?", "", sql)
    sql = sql.replace("'admin_get_settings()',\n    'admin_set_teacher_code", "'admin_get_settings()', 'admin_set_teacher_code")
    sql = sql.replace('-- The account named "metalworks" is the site admin. The first profile created with that\n-- name becomes admin; after that the name is reserved so nobody else can take it.\n',
                      "-- In Cinnabar the first admin is set with SQL (see the top of this file).\n")
    sql = sql.replace("  delete from auth.users where id = v_uid;", "  delete from public.profiles where id = v_uid;  -- leaves Cesium only; the Cinnabar account and its files stay")
    sql = sql.replace("  delete from auth.users where id = p_user;", "  delete from public.profiles where id = p_user;  -- removes them from Cesium, not from Cinnabar")
    assert "delete from auth.users" not in sql and "insert into auth.users" not in sql and "metalworks" not in sql.lower(), "Cesium-only account code left"
    # ── rename into the shared public schema ──
    ns = names(sql)
    pat = re.compile(r"\bpublic\.(" + "|".join(ns) + r")\b")
    sql = pat.sub(r"public.ce_\1", sql)
    sql = re.sub(r"'(" + "|".join(ns) + r")\(", r"'ce_\1(", sql)                       # function lists in do-blocks
    sql = re.sub(r"(create (?:unique )?index (?:if not exists )?)(\w+)", r"\1ce_\2", sql)  # index names are schema-wide
    for a, b in BUCKETS.items(): sql = sql.replace(f"'{a}'", f"'{b}'")
    sql = sql.replace("on_auth_user_auto_confirm", "ce_on_auth_user_auto_confirm")
    left = [n for n in ns if re.search(rf"(?<![\w.]){n}\(", sql) and n not in ("ce_" + n,)]
    return sql, ns, left


EDU = """
-- ===================== Cinnabar: edu accounts only =====================
-- profiles.edu comes from the "school account" box at sign-up (db/schema.sql). It is self-declared.
create or replace function public.ce_is_edu() returns boolean language sql stable security definer set search_path = '' as $$
  select coalesce((select edu from public.profiles where id = (select auth.uid())), false) $$;
grant execute on function public.ce_is_edu() to authenticated;

-- every Cesium table: nothing at all unless the caller is an edu account (restrictive = ANDed with Cesium's own policies)
do $$ declare t text; begin
  for t in select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace
           where n.nspname = 'public' and c.relkind = 'r' and c.relname like 'ce\\_%' loop
    execute format('drop policy if exists "cinnabar: edu accounts only" on public.%I', t);
    execute format('create policy "cinnabar: edu accounts only" on public.%I as restrictive for all to public using (public.ce_is_edu()) with check (public.ce_is_edu())', t);
  end loop;
end $$;

-- the Cesium profile is made here (it used to be a trigger on auth.users in Cesium's own project)
create or replace function public.ce_enroll(p_role text, p_name text default null, p_teacher_code text default null)
returns void language plpgsql security definer set search_path = '' as $$
declare
  v_uid uuid := (select auth.uid());
  v_role text := coalesce(p_role, 'student');
  v_name text := trim(coalesce(p_name, ''));
  v_code text;
begin
  if v_uid is null then raise exception 'Sign in first' using errcode = '28000'; end if;
  if not public.ce_is_edu() then raise exception 'Cesium is for education accounts' using errcode = '42501'; end if;
  if exists (select 1 from public.ce_profiles where id = v_uid) then return; end if;
  if v_role not in ('student', 'teacher') then v_role := 'student'; end if;
  if v_role = 'teacher' then
    select value into v_code from public.ce_app_config where key = 'teacher_signup_code';
    if v_code is not null and v_code <> '' and coalesce(p_teacher_code, '') <> v_code then
      raise exception 'Invalid teacher access code' using errcode = 'P0001';
    end if;
  end if;
  if v_name = '' then select coalesce(nullif(display_name, ''), split_part(email, '@', 1), 'Cesium user') into v_name from public.profiles where id = v_uid; end if;
  v_name := left(coalesce(v_name, 'Cesium user'), 40);
  if public.ce_has_blocked_word(v_name) then v_name := public.ce_clean_text(v_name); end if;
  insert into public.ce_profiles (id, role, display_name, coins) values (v_uid, v_role, v_name, case when v_role = 'student' then 100 else 0 end);
  if v_role = 'student' then
    insert into public.ce_coin_ledger (user_id, delta, reason) values (v_uid, 100, 'welcome_bonus');
    perform public.ce__grant_item(v_uid, 'bg_lab');
    perform public.ce__grant_item(v_uid, 'head_cap');
  else
    perform public.ce__grant_medal(v_uid, 'medal_educator');
  end if;
end $$;
revoke execute on function public.ce_enroll(text, text, text) from public, anon;
grant execute on function public.ce_enroll(text, text, text) to authenticated;
"""


def gate(sql, ns):
    """Adds an edu check at the top of every plpgsql RPC body that authenticated users can call."""
    n = 0
    in_policies = set(re.findall(r"public\.(ce_\w+)\(", " ".join(re.findall(r"create policy.*?;", sql, re.S))))
    def add(m):
        nonlocal n
        head, body = m.group(1), m.group(2)
        fn = re.match(r"create or replace function public\.(\w+)", head).group(1)
        if "returns trigger" in head or "security definer" not in head or fn in ("ce_is_edu", "ce_enroll") or fn in in_policies:
            return m.group(0)
        if "language plpgsql" in head:
            nb = re.sub(r"\nbegin\n", "\nbegin\n  if not public.ce_is_edu() then raise exception 'Cesium is for education accounts' using errcode = '42501'; end if;\n", body, count=1)
        else:  # language sql helpers answer only about the caller; non-edu callers have no Cesium rows to ask about
            return m.group(0)
        if nb != body: n += 1
        return head + "as $$" + nb + "$$;"
    sql = re.sub(r"(create or replace function public\.ce_\w+\(.*?\).*?)as \$\$(.*?)\$\$;", add, sql, flags=re.S)
    return sql, n


def main():
    sql, ns, left = port(SRC.read_text())
    sql, gated = gate(sql, ns)
    body, tail = sql.rsplit("\ncommit;", 1)
    guard = ("-- Cesium inside Cinnabar. GENERATED by tools/cesium_port.py from vendor/cesium/supabase/cesium_setup.sql. Do not edit by hand.\n"
             "-- Run once, after schema.sql and signup.sql. Every table and function is prefixed ce_.\n"
             "-- First admin: update public.ce_profiles set is_admin = true where id = (select id from public.profiles where email = '<you>');\n")
    body = body.replace("begin;\n", "begin;\ndo $$ begin if to_regclass('public.ce_profiles') is not null then raise exception 'Cesium is already installed on this Cinnabar server'; end if; end $$;\n", 1)
    OUT.write_text(guard + body + EDU + "\ncommit;" + tail)
    print(f"{len(ns)} objects renamed, {gated} RPCs gated, wrote {OUT.relative_to(ROOT)}")
    if left: print("check unprefixed calls:", left)


if __name__ == "__main__":
    main()
