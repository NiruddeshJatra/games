-- Checks for 0007. Run 0007_ttt_modes_before.sql, then 0007, then this, all in
-- one transaction (one SQL editor run). It ends by
-- raising an error, so nothing it did (0007 included) is kept. The error says
-- "PASSED" or "FAILED" and lists every check. Uses throwaway zz_test_* accounts.

create temp table zz_tokens(username text, token text);
create temp table zz_out(n serial, k text, v text);
create temp table zz_bad(n serial, what text);

-- Record a check: a failed one is listed at the end and turns the run into FAILED.
create function pg_temp.zz_check(p_what text, p_ok boolean) returns void language sql as $$
  insert into zz_bad(what) select p_what where not coalesce(p_ok, false) $$;

create function pg_temp.zz_tok(p_match uuid, p_seat integer) returns text language sql as $$
  select t.token from zz_tokens t join players p on lower(p.username) = lower(t.username)
    join match_seats s on s.player_id = p.id where s.match_id = p_match and s.seat = p_seat $$;

create function pg_temp.zz_pair(p_mode text, p_seats integer default 2) returns uuid language plpgsql as $$
declare v jsonb;
begin
  v := games_create_room((select token from zz_tokens where username = 'zz_test_a'), 'tictactoe', p_seats, p_mode);
  perform games_join_room((select token from zz_tokens where username = 'zz_test_b'), 'tictactoe', v->>'code');
  if p_seats > 2 then
    perform games_start_now((select token from zz_tokens where username = 'zz_test_a'), (v->>'id')::uuid);
  end if;
  return (v->>'id')::uuid;
end $$;

create function pg_temp.zz_move(p_match uuid, p_cell integer) returns jsonb language plpgsql as $$
declare v_turn smallint;
begin
  select turn into v_turn from matches where id = p_match;
  return games_move(pg_temp.zz_tok(p_match, v_turn), p_match, jsonb_build_object('cell', p_cell));
end $$;

create function pg_temp.zz_try(p_match uuid, p_cell integer) returns text language plpgsql as $$
begin
  perform pg_temp.zz_move(p_match, p_cell);
  return 'ok';
exception when others then
  return sqlerrm;
end $$;

-- Plays a match to the end: computer seats move when due, people play the computer's choice.
create function pg_temp.zz_play_out(p_match uuid) returns jsonb language plpgsql as $$
declare m matches%rowtype; v_bot boolean; i integer; v_modes text[] := '{}';
begin
  for i in 1 .. 3000 loop
    select * into m from matches where id = p_match;
    exit when m.status <> 'playing';
    if not (m.state->>'rmode') = any (v_modes) then v_modes := v_modes || (m.state->>'rmode'); end if;
    select bot into v_bot from match_seats where match_id = p_match and seat = m.turn;
    if v_bot then
      update matches set turn_started = now() - interval '1 second' where id = p_match;
      perform games_advance(p_match);
    else
      perform pg_temp.zz_move(p_match, games_ttt_bot2(m.state, m.turn));
    end if;
  end loop;
  select * into m from matches where id = p_match;
  return jsonb_build_object('status', m.status, 'winner', m.winner, 'rounds', m.state->'round',
                            'wins', m.state->'wins', 'modes', to_jsonb(v_modes), 'steps', i);
end $$;

do $$
declare mid uuid; st jsonb; m matches%rowtype; s1 smallint;
begin
  insert into zz_tokens values
    ('zz_test_a', games_signup('zz_test_a', 'zz-pass-123')->>'token'),
    ('zz_test_b', games_signup('zz_test_b', 'zz-pass-123')->>'token');

  -- matches the old server left open
  update matches set turn_started = now() - interval '1 second' where id = '00000000-0000-0000-0000-0000000000a7';
  perform games_advance('00000000-0000-0000-0000-0000000000a7');
  select * into m from matches where id = '00000000-0000-0000-0000-0000000000a7';
  insert into zz_out(k, v) values ('old match', jsonb_build_object('mode', m.mode, 'board', m.state->'board',
    'moves', m.state->'moves', 'turn', m.turn, 'inround', m.state->'inround')::text);
  perform pg_temp.zz_check('a match in play before 0007 plays on as classic',
    m.mode = 'classic' and m.state->>'moves' = '2' and length(replace(m.state->>'board', '.', '')) = 2
    and m.turn = 1 and m.state->'inround' = '[1, 2]');
  perform pg_temp.zz_check('a waiting match before 0007 becomes classic',
    (select mode = 'classic' from matches where id = '00000000-0000-0000-0000-0000000000a8'));

  -- classic: a series of three round wins
  mid := pg_temp.zz_pair('classic');
  select * into m from matches where id = mid;
  insert into zz_out(k, v) values ('classic start', jsonb_build_object('mode', m.mode, 'rmode', m.state->'rmode',
    'n', m.state->'n', 'round', m.state->'round', 'inround', m.state->'inround', 'turn', m.turn,
    'secs', extract(epoch from m.turn_deadline - m.turn_started),
    'paused', m.turn_started > now())::text);
  perform pg_temp.zz_check('classic starts on 3x3, round 1, 12 s clock, paused',
    m.mode = 'classic' and m.state->>'n' = '3' and m.state->>'round' = '1'
    and extract(epoch from m.turn_deadline - m.turn_started) = 12 and m.turn_started > now());
  perform pg_temp.zz_move(mid, 0); perform pg_temp.zz_move(mid, 3);
  perform pg_temp.zz_move(mid, 1); perform pg_temp.zz_move(mid, 4);
  perform pg_temp.zz_move(mid, 2);
  select * into m from matches where id = mid;
  insert into zz_out(k, v) values ('classic round 1 over', jsonb_build_object('round', m.state->'round',
    'wins', m.state->'wins', 'prev winner', m.state->'prev'->'winner', 'prev line', m.state->'prev'->'line',
    'turn', m.turn, 'starter', m.state->'starter', 'board', m.state->'board')::text);
  perform pg_temp.zz_check('a round win starts round 2 with the other player and a clean board',
    m.state->>'round' = '2' and m.state->'wins' = '{"1": 1, "2": 0}' and m.state->'prev'->>'winner' = '1'
    and m.state->'prev'->'line' = '[0, 1, 2]' and m.turn = 2 and m.state->>'board' = '.........');
  foreach s1 in array array[3, 0, 4, 1, 8, 2]::smallint[] loop perform pg_temp.zz_move(mid, s1); end loop;
  foreach s1 in array array[0, 3, 1, 4, 2]::smallint[] loop perform pg_temp.zz_move(mid, s1); end loop;
  select * into m from matches where id = mid;
  insert into zz_out(k, v) values ('classic match over', jsonb_build_object('status', m.status, 'winner', m.winner,
    'wins', m.state->'wins', 'round', m.state->'round')::text);
  perform pg_temp.zz_check('three round wins take the match',
    m.status = 'over' and m.winner = 1 and m.state->'wins' = '{"1": 3, "2": 0}');

  -- the clock: skip, skip, skip and you are out
  mid := pg_temp.zz_pair('classic');
  update matches set turn_deadline = now() - interval '1 second' where id = mid;
  perform games_advance(mid);
  select * into m from matches where id = mid;
  insert into zz_out(k, v) values ('one skip', jsonb_build_object('turn', m.turn, 'miss', m.state->'miss',
    'secs', extract(epoch from m.turn_deadline - m.turn_started))::text);
  perform pg_temp.zz_check('running out of time skips the turn',
    m.status = 'playing' and m.turn = 2 and m.state->'miss'->>'1' = '1');
  perform pg_temp.zz_move(mid, 4);
  update matches set turn_deadline = now() - interval '1 second' where id = mid;
  perform games_advance(mid);
  perform pg_temp.zz_move(mid, 0);
  update matches set turn_deadline = now() - interval '1 second' where id = mid;
  perform games_advance(mid);
  select * into m from matches where id = mid;
  insert into zz_out(k, v) values ('three skips', jsonb_build_object('status', m.status, 'winner', m.winner,
    'reason', m.end_reason)::text);
  perform pg_temp.zz_check('three skips in a row and you are out',
    m.status = 'over' and m.winner = 2 and m.end_reason = 'timeout');

  -- ultimate
  mid := pg_temp.zz_pair('ultimate');
  perform pg_temp.zz_move(mid, 40);
  select * into m from matches where id = mid;
  st := jsonb_build_object('n', m.state->'n', 'forced', m.state->'forced',
    'outside', pg_temp.zz_try(mid, 0), 'inside', pg_temp.zz_try(mid, 30),
    'secs', extract(epoch from m.turn_deadline - m.turn_started));
  insert into zz_out(k, v) values ('ultimate', st::text);
  perform pg_temp.zz_check('ultimate sends you to the matching board, 17 s clock',
    st->>'n' = '9' and st->>'forced' = '4' and st->>'outside' = 'you cannot play there'
    and st->>'inside' = 'ok' and (st->>'secs')::numeric = 17);

  -- gravity
  mid := pg_temp.zz_pair('gravity');
  st := jsonb_build_object('top', pg_temp.zz_try(mid, 0), 'bottom', pg_temp.zz_try(mid, 22));
  st := st || jsonb_build_object('legal', to_jsonb(games_ttt_legal((select state from matches where id = mid))));
  insert into zz_out(k, v) values ('gravity', st::text);
  perform pg_temp.zz_check('gravity: marks fall to the bottom of 5x5',
    st->>'top' = 'you cannot play there' and st->>'bottom' = 'ok' and st->'legal' = '[20, 21, 17, 23, 24]');

  -- vanishing
  mid := pg_temp.zz_pair('vanishing');
  foreach s1 in array array[0, 8, 1, 7, 5, 3, 6]::smallint[] loop perform pg_temp.zz_move(mid, s1); end loop;
  select * into m from matches where id = mid;
  insert into zz_out(k, v) values ('vanishing', jsonb_build_object('board', m.state->'board',
    'order', m.state->'order', 'moves', m.state->'moves', 'cap', m.state->'cap')::text);
  perform pg_temp.zz_check('vanishing: a fourth mark wipes the oldest',
    m.state->>'board' = '.X.O.XXOO' and m.state->'order'->'1' = '[1, 5, 6]' and m.state->>'cap' = '20');

  -- misere: the line-maker loses the round
  mid := pg_temp.zz_pair('misere');
  foreach s1 in array array[0, 3, 1, 4, 2]::smallint[] loop perform pg_temp.zz_move(mid, s1); end loop;
  select * into m from matches where id = mid;
  insert into zz_out(k, v) values ('misere', jsonb_build_object('prev winner', m.state->'prev'->'winner',
    'wins', m.state->'wins', 'round', m.state->'round')::text);
  perform pg_temp.zz_check('misere: three in a row loses the round',
    m.state->'prev'->>'winner' = '2' and m.state->>'round' = '2');

  -- whole matches with the computer choosing every move
  begin
    insert into zz_out(k, v) values ('mixed 2', pg_temp.zz_play_out(pg_temp.zz_pair('mixed'))::text);
  exception when others then
    insert into zz_out(k, v) values ('mixed 2', 'ERROR ' || sqlerrm);
  end;
  perform pg_temp.zz_check('mixed 2 plays out to the end',
    (select v like '%"status": "over"%' from zz_out where k = 'mixed 2'));
  begin
    insert into zz_out(k, v) values ('mixed 3', pg_temp.zz_play_out(pg_temp.zz_pair('mixed', 3))::text);
  exception when others then
    insert into zz_out(k, v) values ('mixed 3', 'ERROR ' || sqlerrm);
  end;
  perform pg_temp.zz_check('mixed 3 plays out to the end',
    (select v like '%"status": "over"%' from zz_out where k = 'mixed 3'));
  begin
    insert into zz_out(k, v) values ('misere 4', pg_temp.zz_play_out(pg_temp.zz_pair('misere', 4))::text);
  exception when others then
    insert into zz_out(k, v) values ('misere 4', 'ERROR ' || sqlerrm);
  end;
  perform pg_temp.zz_check('misere 4 plays out to the end',
    (select v like '%"status": "over"%' from zz_out where k = 'misere 4'));
  begin
    perform games_create_room((select token from zz_tokens where username = 'zz_test_a'), 'tictactoe', 3, 'ultimate');
    insert into zz_out(k, v) values ('ultimate for 3', 'allowed (wrong)');
  exception when others then
    insert into zz_out(k, v) values ('ultimate for 3', sqlerrm);
  end;
  perform pg_temp.zz_check('no ultimate for 3 players',
    (select v = 'that mode is not open for 3 players' from zz_out where k = 'ultimate for 3'));
  begin
    insert into matches (game, kind, seats, mode) values ('tictactoe', 'room', 2, 'bogus');
    perform pg_temp.zz_check('the table refuses an unknown mode', false);
  exception when check_violation then
    null;
  end;
end $$;

do $$
begin
  raise exception '% %', (select case when count(*) = 0 then 'PASSED' else 'FAILED: ' || string_agg(what, '; ' order by n) end
                          from zz_bad),
    E'\n' || (select string_agg(k || ': ' || v, E'\n' order by n) from zz_out);
end $$;
