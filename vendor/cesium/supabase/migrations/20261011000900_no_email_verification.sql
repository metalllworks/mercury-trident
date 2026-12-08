-- Cesium does not use email verification: every new account is confirmed the moment it is created,
-- so students and teachers can log in right away even if "Confirm email" is left on in the dashboard.
create or replace function public.auto_confirm_email()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  if new.email_confirmed_at is null then
    new.email_confirmed_at := now();
  end if;
  return new;
end;
$$;

revoke execute on function public.auto_confirm_email() from public, anon, authenticated;

drop trigger if exists on_auth_user_auto_confirm on auth.users;
create trigger on_auth_user_auto_confirm
  before insert on auth.users
  for each row execute function public.auto_confirm_email();

-- Confirm anyone who already signed up and got stuck waiting for an email.
update auth.users set email_confirmed_at = now() where email_confirmed_at is null;
