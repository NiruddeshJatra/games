-- Checks for 0008. Run 0008_progression.sql and then this file in one
-- transaction (one execute_sql call): the last statement raises, so nothing is
-- kept. The error text starts with PASSED, or FAILED: and the failed checks.

create temp table zz_tokens(username text, token text);
create temp table zz_out(n serial, k text, v text);
create temp table zz_bad(n serial, what text);

create function pg_temp.zz_check(p_what text, p_ok boolean) returns void language sql as $$
  insert into zz_bad(what) select p_what where not coalesce(p_ok, false) $$;

create function pg_temp.zz_token(p_user text) returns text language sql as $$
  select token from zz_tokens where username = p_user $$;

create function pg_temp.zz_id(p_user text) returns uuid language sql as $$
  select id from players where lower(username) = lower(p_user) $$;

create function pg_temp.zz_seat(p_match uuid, p_user text) returns smallint language sql as $$
  select seat from match_seats where match_id = p_match and player_id = pg_temp.zz_id(p_user) $$;

-- A started 2-player match between two zz players: a room, or a quick match.
create function pg_temp.zz_pair(p_a text, p_b text, p_game text default 'tictactoe', p_kind text default 'room')
returns uuid language plpgsql as $$
declare v jsonb;
begin
  if p_kind = 'room' then
    v := games_create_room(pg_temp.zz_token(p_a), p_game, 2, 'classic');
    perform games_join_room(pg_temp.zz_token(p_b), p_game, v->>'code');
  else
    perform games_quick_match(pg_temp.zz_token(p_a), p_game, 2, 'classic');
    v := games_quick_match(pg_temp.zz_token(p_b), p_game, 2, 'classic');
  end if;
  return (v->>'id')::uuid;
end $$;

-- XP the match paid the seat, leaving out goal rewards.
create function pg_temp.zz_match_xp(p_match uuid, p_user text) returns integer language sql as $$
  select coalesce(s.xp_gain, 0) - coalesce((select sum(case g->>'period' when 'day' then 50 else 200 end)
                                              from jsonb_array_elements(s.goals_done) g), 0)::integer
    from match_seats s where s.match_id = p_match and s.player_id = pg_temp.zz_id(p_user) $$;

do $$
declare mid uuid; v jsonb;
begin
  insert into zz_tokens values
    ('zz_test_a', games_signup('zz_test_a', 'zz-pass-123')->>'token'),
    ('zz_test_b', games_signup('zz_test_b', 'zz-pass-123')->>'token'),
    ('zz_test_c', games_signup('zz_test_c', 'zz-pass-123')->>'token'),
    ('zz_test_d', games_signup('zz_test_d', 'zz-pass-123')->>'token');

  -- ── XP and ranks ──
  mid := pg_temp.zz_pair('zz_test_a', 'zz_test_b');
  perform games_finish(mid, pg_temp.zz_seat(mid, 'zz_test_a'), 'normal');
  perform pg_temp.zz_check('a win pays 30 XP and a loss 10',
    pg_temp.zz_match_xp(mid, 'zz_test_a') = 30 and pg_temp.zz_match_xp(mid, 'zz_test_b') = 10);

  mid := pg_temp.zz_pair('zz_test_a', 'zz_test_b');
  perform games_finish(mid, 0::smallint, 'normal');
  perform pg_temp.zz_check('a draw pays 15 each',
    pg_temp.zz_match_xp(mid, 'zz_test_a') = 15 and pg_temp.zz_match_xp(mid, 'zz_test_b') = 15);

  mid := pg_temp.zz_pair('zz_test_a', 'zz_test_b');
  perform games_leave(pg_temp.zz_token('zz_test_b'), mid);
  insert into zz_out(k, v) values ('resign', (select jsonb_build_object('status', status, 'reason', end_reason)
                                                from matches where id = mid)::text);
  perform pg_temp.zz_check('leaving pays nothing; the one left wins 30',
    pg_temp.zz_match_xp(mid, 'zz_test_b') = 0 and pg_temp.zz_match_xp(mid, 'zz_test_a') = 30);

  update players set xp = 290 where id = pg_temp.zz_id('zz_test_c');
  mid := pg_temp.zz_pair('zz_test_c', 'zz_test_d');
  perform games_finish(mid, pg_temp.zz_seat(mid, 'zz_test_c'), 'normal');
  perform pg_temp.zz_check('crossing 300 XP reaches chalk',
    (select rank_up = 'chalk' from match_seats where match_id = mid and player_id = pg_temp.zz_id('zz_test_c')));

  v := games_profile('zz_test_c');
  perform pg_temp.zz_check('the profile shows XP, rank and look',
    (v->>'xp')::int >= 320 and v->>'rank' = 'chalk' and v->>'look' = 'classic');

  -- (later sections add their checks here)
end $$;

do $$
begin
  raise exception '% %', (select case when count(*) = 0 then 'PASSED' else 'FAILED: ' || string_agg(what, '; ' order by n) end
                          from zz_bad),
    E'\n' || coalesce((select string_agg(k || ': ' || v, E'\n' order by n) from zz_out), '');
end $$;
