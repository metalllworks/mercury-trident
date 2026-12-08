-- Two-step verification: once an account has a verified authenticator, sessions that skipped the code get no rows.
-- Re-run after adding tables.
create or replace function public.cb_aal_ok() returns boolean
language sql stable security definer set search_path = '' as $$
  select coalesce(auth.jwt() ->> 'aal', 'aal1') = 'aal2'
      or not exists (select 1 from auth.mfa_factors f where f.user_id = auth.uid() and f.status = 'verified')
$$;
revoke all on function public.cb_aal_ok() from public;
grant execute on function public.cb_aal_ok() to authenticated;

do $$
declare t record;
begin
  for t in
    select n.nspname, c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace
    where c.relkind = 'r' and c.relrowsecurity
      and (n.nspname = 'public' or (n.nspname = 'storage' and c.relname = 'objects'))
  loop
    execute format('drop policy if exists cb_mfa on %I.%I', t.nspname, t.relname);
    execute format('create policy cb_mfa on %I.%I as restrictive for all to authenticated using (public.cb_aal_ok()) with check (public.cb_aal_ok())', t.nspname, t.relname);
  end loop;
end $$;
