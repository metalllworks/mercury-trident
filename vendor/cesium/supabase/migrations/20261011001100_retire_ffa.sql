-- FFA Fight has been removed. New games can't use it; any open FFA lobbies are cancelled.
create or replace function public.valid_mode(p_play_type text, p_mode text)
returns boolean language sql immutable as $$
  select case p_play_type
    when 'solo' then p_mode in ('classic','vault','nitro','tycoon','speedrun')
    when 'team' then p_mode in ('classic','nitro_relay','territory','team_vault')
    when 'live' then p_mode in ('stock_rush','head2head','vault','nitro','tug_of_war','tycoon','territory')
    else false end;
$$;

update public.live_sessions set status = 'cancelled'
 where mode = 'ffa_fight' and status in ('scheduled', 'lobby', 'running');
