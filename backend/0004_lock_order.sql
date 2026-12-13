-- 0004: take the match row's lock before touching its seats.
--
-- games_poll used to update the caller's seat (last_seen) and only then lock
-- the match inside games_advance, while games_move and the rating code lock the
-- match first and then write every seat. Two calls on one match could each hold
-- the lock the other wanted, and Postgres killed one of them ("deadlock
-- detected"). Every function now locks matches first, then seats.

create or replace function public.games_poll(p_token text, p_match uuid) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me uuid := games_player(p_token);
begin
  perform 1 from matches where id = p_match for update;
  update match_seats set last_seen = now() where match_id = p_match and player_id = v_me;
  perform games_drop_stale(p_match);
  perform games_advance(p_match);
  return games_view(p_match, v_me);
end $$;

-- Waiting seats stay only while their person keeps checking on them.
create or replace function public.games_drop_stale(p_match uuid) returns void
language plpgsql security definer set search_path = public as $$
begin
  -- lock the waiting tables first, in a fixed order, so two callers never cross
  perform 1 from matches
   where status = 'waiting' and (p_match is null or id = p_match)
   order by id for update;
  with d as (
    delete from match_seats s using matches m
     where m.id = s.match_id and m.status = 'waiting' and not s.bot
       and s.last_seen < now() - interval '15 seconds'
       and (p_match is null or m.id = p_match)
    returning s.match_id)
  update matches set version = version + 1, updated_at = now() where id in (select match_id from d);
  update matches m set status = 'cancelled', version = version + 1, updated_at = now()
   where m.status = 'waiting' and (p_match is null or m.id = p_match)
     and not exists (select 1 from match_seats s where s.match_id = m.id);
end $$;

revoke all on function public.games_drop_stale(uuid) from public, anon, authenticated;
grant execute on function public.games_poll(text, uuid) to anon, authenticated;
