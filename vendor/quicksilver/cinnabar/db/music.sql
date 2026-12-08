-- EarCandy catalog songs: liked songs, songs in playlists, and the shared song -> YouTube match list. Safe to run again.
create table if not exists public.ea_saved (
  owner uuid not null default auth.uid() references auth.users on delete cascade,
  dz bigint not null,
  song jsonb not null check (octet_length(song::text) < 4000),
  created_at timestamptz not null default now(),
  primary key (owner, dz)
);
alter table public.ea_saved enable row level security;
drop policy if exists "own saved songs" on public.ea_saved;
create policy "own saved songs" on public.ea_saved for all to authenticated using (owner = auth.uid()) with check (owner = auth.uid());
grant select, insert, delete on public.ea_saved to authenticated;

create table if not exists public.ea_yt (
  dz bigint primary key,
  yt text not null check (yt ~ '^[A-Za-z0-9_-]{11}$'),
  found_by uuid default auth.uid(),
  created_at timestamptz not null default now()
);
alter table public.ea_yt enable row level security;
drop policy if exists "read matches" on public.ea_yt;
drop policy if exists "add matches" on public.ea_yt;
create policy "read matches" on public.ea_yt for select to authenticated using (true);
create policy "add matches" on public.ea_yt for insert to authenticated with check (found_by = auth.uid());
grant select, insert on public.ea_yt to authenticated;

alter table public.mc_playlists add column if not exists songs jsonb not null default '[]';
do $$ begin
  alter table public.mc_playlists add constraint mc_playlists_songs_max check (jsonb_typeof(songs) = 'array' and jsonb_array_length(songs) <= 500 and octet_length(songs::text) < 1000000);
exception when duplicate_object then null; end $$;
