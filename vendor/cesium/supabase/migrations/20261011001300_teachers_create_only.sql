-- Teachers never join classes; they only create them. This also applies to the admin
-- "join any class" tool: switch your own view to student first.
create or replace function public.admin_join_class(p_class uuid)
returns void language plpgsql security definer set search_path = '' as $$
begin
  perform public._require_admin();
  if public.is_teacher() then
    raise exception 'Teachers can''t join classes. Switch to the student view first.' using errcode = 'P0001';
  end if;
  insert into public.class_members (class_id, user_id) values (p_class, (select auth.uid())) on conflict do nothing;
end;
$$;
