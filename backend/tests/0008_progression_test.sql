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

create function pg_temp.zz_move(p_match uuid, p_cell integer) returns jsonb language plpgsql as $$
declare v_token text;
begin
  select t.token into v_token from matches m join match_seats s on s.match_id = m.id and s.seat = m.turn
    join players p on p.id = s.player_id join zz_tokens t on lower(t.username) = lower(p.username)
   where m.id = p_match;
  return games_move(v_token, p_match, jsonb_build_object('cell', p_cell));
end $$;

-- Give a player today's goal with this key and target, whatever today's pick is.
create function pg_temp.zz_goal(p_user text, p_key text, p_target integer) returns void language sql as $$
  insert into player_goals (player_id, period, starts, key, target)
  values (pg_temp.zz_id(p_user), 'day', games_period_start('day'), p_key, p_target)
  on conflict do nothing $$;

create function pg_temp.zz_goal_row(p_user text, p_key text) returns player_goals language sql as $$
  select * from player_goals where player_id = pg_temp.zz_id(p_user) and period = 'day'
     and starts = games_period_start('day') and key = p_key $$;

-- XP the match paid the seat, leaving out goal rewards.
create function pg_temp.zz_match_xp(p_match uuid, p_user text) returns integer language sql as $$
  select coalesce(s.xp_gain, 0) - coalesce((select sum(case g->>'period' when 'day' then 50 else 200 end)
                                              from jsonb_array_elements(s.goals_done) g), 0)::integer
    from match_seats s where s.match_id = p_match and s.player_id = pg_temp.zz_id(p_user) $$;

do $$
declare mid uuid; mid2 uuid; v jsonb; g player_goals%rowtype; c integer; v_err text; v_ch uuid;
begin
  insert into zz_tokens values
    ('zz_test_a', games_signup('zz_test_a', 'zz-pass-123')->>'token'),
    ('zz_test_b', games_signup('zz_test_b', 'zz-pass-123')->>'token'),
    ('zz_test_c', games_signup('zz_test_c', 'zz-pass-123')->>'token'),
    ('zz_test_d', games_signup('zz_test_d', 'zz-pass-123')->>'token'),
    ('zz_test_e', games_signup('zz_test_e', 'zz-pass-123')->>'token'),
    ('zz_test_f', games_signup('zz_test_f', 'zz-pass-123')->>'token');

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

  -- ── Goals ──
  perform pg_temp.zz_check('the same day always picks the same goals',
    games_goal_keys('day', '2026-12-19') = games_goal_keys('day', '2026-12-19')
    and jsonb_array_length(games_goal_keys('day', '2026-12-19')) = 3
    and jsonb_array_length(games_goal_keys('week', '2026-12-14')) = 1
    and games_goal_keys('day', '2026-12-19') <> games_goal_keys('day', '2026-12-20'));

  perform pg_temp.zz_goal('zz_test_e', 'play', 3);
  perform pg_temp.zz_goal('zz_test_e', 'win', 2);
  mid := pg_temp.zz_pair('zz_test_e', 'zz_test_f');
  perform games_finish(mid, pg_temp.zz_seat(mid, 'zz_test_e'), 'normal');
  perform pg_temp.zz_check('a won match moves play and win',
    (pg_temp.zz_goal_row('zz_test_e', 'play')).progress = 1 and (pg_temp.zz_goal_row('zz_test_e', 'win')).progress = 1);
  mid2 := pg_temp.zz_pair('zz_test_e', 'zz_test_f');
  perform games_finish(mid2, pg_temp.zz_seat(mid2, 'zz_test_e'), 'normal');
  select count(*) into c from match_seats s, jsonb_array_elements(coalesce(s.goals_done, '[]')) d
   where s.match_id in (mid, mid2) and s.player_id = pg_temp.zz_id('zz_test_e')
     and d->>'key' = 'win' and d->>'period' = 'day';
  insert into zz_out(k, v) values ('win 2', (select goals_done::text from match_seats
                                             where match_id = mid2 and player_id = pg_temp.zz_id('zz_test_e')));
  perform pg_temp.zz_check('finishing win 2 pays once and is listed in the match',
    (pg_temp.zz_goal_row('zz_test_e', 'win')).done and c = 1
    and (select xp_gain >= 80 from match_seats where match_id = mid2 and player_id = pg_temp.zz_id('zz_test_e')));
  mid := pg_temp.zz_pair('zz_test_e', 'zz_test_f');
  perform games_finish(mid, pg_temp.zz_seat(mid, 'zz_test_e'), 'normal');
  perform pg_temp.zz_check('a done goal stays at its target',
    (pg_temp.zz_goal_row('zz_test_e', 'win')).progress = 2);

  perform pg_temp.zz_goal('zz_test_e', 'round_misere', 1);
  perform pg_temp.zz_goal('zz_test_f', 'round_misere', 1);
  v := games_create_room(pg_temp.zz_token('zz_test_e'), 'tictactoe', 2, 'misere');
  perform games_join_room(pg_temp.zz_token('zz_test_f'), 'tictactoe', v->>'code');
  mid := (v->>'id')::uuid;
  perform pg_temp.zz_move(mid, 0); perform pg_temp.zz_move(mid, 3);
  perform pg_temp.zz_move(mid, 1); perform pg_temp.zz_move(mid, 4);
  perform pg_temp.zz_move(mid, 2);
  perform pg_temp.zz_check('winning a misere round moves round_misere for the winner only',
    (select (s.player_id = pg_temp.zz_id('zz_test_e')) = (pg_temp.zz_goal_row('zz_test_e', 'round_misere')).done
       and (s.player_id = pg_temp.zz_id('zz_test_f')) = (pg_temp.zz_goal_row('zz_test_f', 'round_misere')).done
       from match_seats s where s.match_id = mid and s.seat = 2));

  v := games_lobby(pg_temp.zz_token('zz_test_a'), 'tictactoe');
  insert into zz_out(k, v) values ('lobby', v::text);
  perform pg_temp.zz_check('the lobby lists 3 day goals and 1 week goal',
    (select count(*) filter (where g2->>'period' = 'day') = 3 and count(*) filter (where g2->>'period' = 'week') = 1
       from jsonb_array_elements(v->'goals') g2)
    and v->>'rank' is not null and (v->>'next_at')::int > (v->>'xp')::int);

  -- ── The crown and head-to-head ──
  delete from crowns where game = 'dots';
  mid := pg_temp.zz_pair('zz_test_a', 'zz_test_b', 'dots', 'quick');
  perform games_finish(mid, pg_temp.zz_seat(mid, 'zz_test_a'), 'normal');
  perform pg_temp.zz_check('the first quick-match winner takes a free crown',
    (select crown = 'taken' from matches where id = mid)
    and (select holder = pg_temp.zz_id('zz_test_a') from crowns where game = 'dots'));
  mid := pg_temp.zz_pair('zz_test_a', 'zz_test_b', 'dots', 'quick');
  perform games_finish(mid, pg_temp.zz_seat(mid, 'zz_test_a'), 'normal');
  perform pg_temp.zz_check('the holder winning is a defence',
    (select crown = 'defended' from matches where id = mid)
    and (select defences = 1 from crowns where game = 'dots'));
  mid := pg_temp.zz_pair('zz_test_a', 'zz_test_b', 'dots', 'room');
  perform games_finish(mid, pg_temp.zz_seat(mid, 'zz_test_b'), 'normal');
  perform pg_temp.zz_check('an invite room never moves the crown',
    (select crown is null from matches where id = mid)
    and (select holder = pg_temp.zz_id('zz_test_a') from crowns where game = 'dots'));
  mid := pg_temp.zz_pair('zz_test_a', 'zz_test_b', 'dots', 'quick');
  perform games_finish(mid, pg_temp.zz_seat(mid, 'zz_test_b'), 'normal');
  perform pg_temp.zz_check('the challenger winning takes it',
    (select crown = 'taken' from matches where id = mid)
    and (select holder = pg_temp.zz_id('zz_test_b') and defences = 0 from crowns where game = 'dots'));
  perform pg_temp.zz_check('the lobby shows the holder',
    (games_lobby(pg_temp.zz_token('zz_test_c'), 'dots')->'crown'->>'holder') = 'zz_test_b');
  update crowns set last_win = now() - interval '8 days' where game = 'dots';
  perform pg_temp.zz_check('a lapsed crown shows as free',
    games_lobby(pg_temp.zz_token('zz_test_c'), 'dots')->'crown' = 'null'::jsonb
    or games_lobby(pg_temp.zz_token('zz_test_c'), 'dots')->'crown' is null);
  mid := pg_temp.zz_pair('zz_test_c', 'zz_test_d', 'dots', 'quick');
  perform games_finish(mid, pg_temp.zz_seat(mid, 'zz_test_d'), 'normal');
  perform pg_temp.zz_check('the next winner takes a lapsed crown',
    (select holder = pg_temp.zz_id('zz_test_d') from crowns where game = 'dots'));

  perform pg_temp.zz_check('the pair record reads from both sides',
    games_h2h('dots', pg_temp.zz_id('zz_test_a'), pg_temp.zz_id('zz_test_b')) = '{"you": 2, "them": 2, "draws": 0}'
    and games_h2h('dots', pg_temp.zz_id('zz_test_b'), pg_temp.zz_id('zz_test_a')) = '{"you": 2, "them": 2, "draws": 0}'
    and games_h2h('dots', pg_temp.zz_id('zz_test_a'), pg_temp.zz_id('zz_test_e')) = '{"you": 0, "them": 0, "draws": 0}');

  -- ── Looks, stickers, revenge and the view ──
  begin
    perform games_set_look(pg_temp.zz_token('zz_test_f'), 'gold');
    v_err := 'allowed';
  exception when others then
    v_err := sqlerrm;
  end;
  perform games_set_look(pg_temp.zz_token('zz_test_c'), 'rose');
  perform pg_temp.zz_check('a look above your rank is refused; an earned one is kept',
    v_err = 'that look opens at gold ink'
    and (select look = 'rose' from players where id = pg_temp.zz_id('zz_test_c')));

  mid := pg_temp.zz_pair('zz_test_c', 'zz_test_d');
  v := games_react(pg_temp.zz_token('zz_test_c'), mid, 'gg');
  begin
    perform games_react(pg_temp.zz_token('zz_test_c'), mid, 'nice');
    v_err := 'allowed';
  exception when others then
    v_err := sqlerrm;
  end;
  perform pg_temp.zz_check('a sticker shows in the view; a second within 3 s is refused',
    (select p2->>'sticker' = 'gg' and (p2->>'sticker_ms')::int < 3000 and p2->>'look' = 'rose' and p2->>'rank' = 'chalk'
       from jsonb_array_elements(v->'players') p2 where p2->>'username' = 'zz_test_c')
    and v_err = 'easy on the stickers');
  begin
    perform games_react(pg_temp.zz_token('zz_test_d'), mid, 'boo');
    v_err := 'allowed';
  exception when others then
    v_err := sqlerrm;
  end;
  perform pg_temp.zz_check('an unknown sticker is refused', v_err = 'no such sticker');

  perform games_finish(mid, pg_temp.zz_seat(mid, 'zz_test_c'), 'normal');
  v := games_view(mid, pg_temp.zz_id('zz_test_d'));
  insert into zz_out(k, v) values ('view after', (v->'h2h')::text);
  perform pg_temp.zz_check('the finished view carries the record and the XP',
    v->'h2h'->>'them' = '2' and v->'h2h'->>'you' = '0'   -- c also beat d in the chalk check above
    and (select (p2->>'xp_gain')::int >= 10 from jsonb_array_elements(v->'players') p2 where p2->>'username' = 'zz_test_d'));

  v := games_revenge(pg_temp.zz_token('zz_test_d'), mid);
  perform pg_temp.zz_check('revenge again gives the same room',
    games_revenge(pg_temp.zz_token('zz_test_d'), mid)->>'id' = v->>'id' and v->>'status' = 'waiting');
  begin
    perform games_revenge(pg_temp.zz_token('zz_test_c'), mid);
    v_err := 'allowed';
  exception when others then
    v_err := sqlerrm;
  end;
  perform pg_temp.zz_check('the winner cannot ask for revenge', v_err like 'revenge is for%');
  v_ch := (games_lobby(pg_temp.zz_token('zz_test_c'), 'tictactoe')->'challenges'->0->>'id')::uuid;
  perform pg_temp.zz_check('the winner''s lobby lists the challenge',
    (games_lobby(pg_temp.zz_token('zz_test_c'), 'tictactoe')->'challenges'->0->>'from') = 'zz_test_d');
  v := games_answer_challenge(pg_temp.zz_token('zz_test_c'), v_ch, true);
  perform pg_temp.zz_check('saying yes starts the match', v->>'status' = 'playing');
  begin
    perform games_answer_challenge(pg_temp.zz_token('zz_test_c'), v_ch, true);
    v_err := 'allowed';
  exception when others then
    v_err := sqlerrm;
  end;
  perform pg_temp.zz_check('a challenge answered once is gone', v_err = 'that challenge is gone');

  mid := pg_temp.zz_pair('zz_test_a', 'zz_test_b');
  perform games_finish(mid, pg_temp.zz_seat(mid, 'zz_test_b'), 'normal');
  v := games_revenge(pg_temp.zz_token('zz_test_a'), mid);
  v_ch := (games_lobby(pg_temp.zz_token('zz_test_b'), 'tictactoe')->'challenges'->0->>'id')::uuid;
  perform games_answer_challenge(pg_temp.zz_token('zz_test_b'), v_ch, false);
  perform pg_temp.zz_check('not now closes the challenger''s room',
    (select status = 'cancelled' from matches where id = (v->>'id')::uuid));

  insert into player_goals (player_id, period, starts, key, target)
  values (pg_temp.zz_id('zz_test_f'), 'day', games_period_start('day') - 30, 'play', 3);
  perform games_lobby(pg_temp.zz_token('zz_test_f'), 'tictactoe');
  perform pg_temp.zz_check('goal rows from old weeks are pruned',
    not exists (select 1 from player_goals where player_id = pg_temp.zz_id('zz_test_f')
                 and starts < games_period_start('week') - 7));

  perform pg_temp.zz_check('only client functions are open to the app',
    has_function_privilege('anon', 'public.games_lobby(text,text)', 'execute')
    and has_function_privilege('anon', 'public.games_react(text,uuid,text)', 'execute')
    and not has_function_privilege('anon', 'public.games_progress(uuid)', 'execute')
    and not has_function_privilege('anon', 'public.games_give_xp(uuid,smallint,uuid,integer)', 'execute'));

end $$;

do $$
begin
  raise exception '% %', (select case when count(*) = 0 then 'PASSED' else 'FAILED: ' || string_agg(what, '; ' order by n) end
                          from zz_bad),
    E'\n' || coalesce((select string_agg(k || ': ' || v, E'\n' order by n) from zz_out), '');
end $$;
