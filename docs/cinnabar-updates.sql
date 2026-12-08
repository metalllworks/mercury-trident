-- Mercury system updates through Cinnabar. Paste into Supabase: SQL Editor -> New query -> Run. Safe to run twice.
-- Anyone can read the update list and download files; only your service-role key (used by tools/mercury-publish-update) can add them.
-- Every update is also signed with your own Ed25519 key, so even someone who got into Supabase couldn't push a fake one.
create table if not exists public.mercury_updates (
  version    text primary key,
  url        text not null,
  sha256     text not null,
  size       bigint not null,
  notes      text not null default '',
  signature  text not null,
  created_at timestamptz not null default now()
);
alter table public.mercury_updates enable row level security;
drop policy if exists "anyone can read updates" on public.mercury_updates;
create policy "anyone can read updates" on public.mercury_updates for select using (true);
insert into storage.buckets (id, name, public) values ('updates', 'updates', true) on conflict (id) do nothing;
