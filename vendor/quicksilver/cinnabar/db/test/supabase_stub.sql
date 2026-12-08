-- Minimal Supabase stand-in so the Cinnabar SQL can be tested on plain Postgres. Test use only.
create schema if not exists extensions;
create extension if not exists pgcrypto with schema extensions;  -- where Supabase keeps it
do $$ begin execute format('alter database %I set search_path = "$user", public, extensions', current_database()); end $$;
set search_path = "$user", public, extensions;
do $$ begin create role anon nologin; exception when duplicate_object then null; end $$;
do $$ begin create role authenticated nologin; exception when duplicate_object then null; end $$;
do $$ begin create role service_role nologin bypassrls; exception when duplicate_object then null; end $$;
create schema if not exists auth;
create table if not exists auth.users (id uuid primary key, email text, raw_user_meta_data jsonb default '{}', encrypted_password text, email_confirmed_at timestamptz,
  instance_id uuid, aud text, role text, created_at timestamptz default now(), updated_at timestamptz default now(), confirmation_token text, recovery_token text,
  email_change_token_new text, email_change text, raw_app_meta_data jsonb default '{}', email_change_token_current text, reauthentication_token text,
  phone_change text, phone_change_token text, last_sign_in_at timestamptz);
create table if not exists auth.identities (id uuid default gen_random_uuid() primary key, user_id uuid, provider_id text, identity_data jsonb, provider text, last_sign_in_at timestamptz, created_at timestamptz, updated_at timestamptz);
create or replace function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claims', true)::json ->> 'sub', '')::uuid $$;
create or replace function auth.jwt() returns jsonb language sql stable as $$ select coalesce(nullif(current_setting('request.jwt.claims', true), ''), '{}')::jsonb $$;
create or replace function auth.role() returns text language sql stable as $$ select current_user::text $$;
create schema if not exists storage;
create table if not exists storage.buckets (id text primary key, name text, public boolean, file_size_limit bigint, allowed_mime_types text[]);
create table if not exists storage.objects (id uuid default gen_random_uuid() primary key, bucket_id text, name text, owner uuid, metadata jsonb);
create or replace function storage.foldername(name text) returns text[] language sql as $$ select string_to_array(name, '/') $$;
alter table storage.objects enable row level security;
do $$ begin create publication supabase_realtime; exception when duplicate_object then null; end $$;
grant usage on schema public, auth, storage to anon, authenticated;
grant execute on all functions in schema auth to anon, authenticated;
alter default privileges in schema public grant all on tables to anon, authenticated;
alter default privileges in schema public grant all on functions to anon, authenticated;
grant all on all tables in schema public to anon, authenticated;
-- realtime broadcast authorisation and pgcrypto in "extensions", as on Supabase (used by cesium.sql and signup.sql)
create schema if not exists realtime;
create table if not exists realtime.messages (id bigserial primary key, topic text, extension text, payload jsonb);
create or replace function realtime.topic() returns text language sql stable as $$ select current_setting('realtime.topic', true) $$;
alter table realtime.messages enable row level security;
grant usage on schema extensions, realtime, storage, auth to anon, authenticated;
create table if not exists auth.mfa_factors (id uuid default gen_random_uuid() primary key, user_id uuid, status text, factor_type text default 'totp');
