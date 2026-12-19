-- Checks for 0007. Run it right after 0007 in the same transaction; it ends by
-- raising an error that carries the results, so nothing it did (0007 included)
-- is kept. Uses throwaway zz_test_* accounts.

create temp table zz_tokens(username text, token text);
create temp table zz_out(n serial, k text, v text);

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

  -- classic: a series of three round wins
  mid := pg_temp.zz_pair('classic');
  select * into m from matches where id = mid;
  insert into zz_out(k, v) values ('classic start', jsonb_build_object('mode', m.mode, 'rmode', m.state->'rmode',
    'n', m.state->'n', 'round', m.state->'round', 'inround', m.state->'inround', 'turn', m.turn,
    'secs', extract(epoch from m.turn_deadline - m.turn_started),
    'paused', m.turn_started > now())::text);
  perform pg_temp.zz_move(mid, 0); perform pg_temp.zz_move(mid, 3);
  perform pg_temp.zz_move(mid, 1); perform pg_temp.zz_move(mid, 4);
  perform pg_temp.zz_move(mid, 2);
  select * into m from matches where id = mid;
  insert into zz_out(k, v) values ('classic round 1 over', jsonb_build_object('round', m.state->'round',
    'wins', m.state->'wins', 'prev winner', m.state->'prev'->'winner', 'prev line', m.state->'prev'->'line',
    'turn', m.turn, 'starter', m.state->'starter', 'board', m.state->'board')::text);
  foreach s1 in array array[3, 0, 4, 1, 8, 2]::smallint[] loop perform pg_temp.zz_move(mid, s1); end loop;
  foreach s1 in array array[0, 3, 1, 4, 2]::smallint[] loop perform pg_temp.zz_move(mid, s1); end loop;
  select * into m from matches where id = mid;
  insert into zz_out(k, v) values ('classic match over', jsonb_build_object('status', m.status, 'winner', m.winner,
    'wins', m.state->'wins', 'round', m.state->'round')::text);

  -- the clock: skip, skip, skip and you are out
  mid := pg_temp.zz_pair('classic');
  update matches set turn_deadline = now() - interval '1 second' where id = mid;
  perform games_advance(mid);
  select * into m from matches where id = mid;
  insert into zz_out(k, v) values ('one skip', jsonb_build_object('turn', m.turn, 'miss', m.state->'miss',
    'secs', extract(epoch from m.turn_deadline - m.turn_started))::text);
  perform pg_temp.zz_move(mid, 4);
  update matches set turn_deadline = now() - interval '1 second' where id = mid;
  perform games_advance(mid);
  perform pg_temp.zz_move(mid, 0);
  update matches set turn_deadline = now() - interval '1 second' where id = mid;
  perform games_advance(mid);
  select * into m from matches where id = mid;
  insert into zz_out(k, v) values ('three skips', jsonb_build_object('status', m.status, 'winner', m.winner,
    'reason', m.end_reason)::text);

  -- ultimate
  mid := pg_temp.zz_pair('ultimate');
  perform pg_temp.zz_move(mid, 40);
  select * into m from matches where id = mid;
  insert into zz_out(k, v) values ('ultimate', jsonb_build_object('n', m.state->'n', 'forced', m.state->'forced',
    'outside', pg_temp.zz_try(mid, 0), 'inside', pg_temp.zz_try(mid, 30),
    'secs', extract(epoch from m.turn_deadline - m.turn_started))::text);

  -- gravity
  mid := pg_temp.zz_pair('gravity');
  insert into zz_out(k, v) values ('gravity', jsonb_build_object('top', pg_temp.zz_try(mid, 0),
    'bottom', pg_temp.zz_try(mid, 22), 'legal', to_jsonb(games_ttt_legal((select state from matches where id = mid))))::text);

  -- vanishing
  mid := pg_temp.zz_pair('vanishing');
  foreach s1 in array array[0, 8, 1, 7, 5, 3, 6]::smallint[] loop perform pg_temp.zz_move(mid, s1); end loop;
  select * into m from matches where id = mid;
  insert into zz_out(k, v) values ('vanishing', jsonb_build_object('board', m.state->'board',
    'order', m.state->'order', 'moves', m.state->'moves', 'cap', m.state->'cap')::text);

  -- misere: the line-maker loses the round
  mid := pg_temp.zz_pair('misere');
  foreach s1 in array array[0, 3, 1, 4, 2]::smallint[] loop perform pg_temp.zz_move(mid, s1); end loop;
  select * into m from matches where id = mid;
  insert into zz_out(k, v) values ('misere', jsonb_build_object('prev winner', m.state->'prev'->'winner',
    'wins', m.state->'wins', 'round', m.state->'round')::text);

  -- whole matches with the computer choosing every move
  begin
    insert into zz_out(k, v) values ('mixed 2', pg_temp.zz_play_out(pg_temp.zz_pair('mixed'))::text);
  exception when others then
    insert into zz_out(k, v) values ('mixed 2', 'ERROR ' || sqlerrm);
  end;
  begin
    insert into zz_out(k, v) values ('mixed 3', pg_temp.zz_play_out(pg_temp.zz_pair('mixed', 3))::text);
  exception when others then
    insert into zz_out(k, v) values ('mixed 3', 'ERROR ' || sqlerrm);
  end;
  begin
    insert into zz_out(k, v) values ('misere 4', pg_temp.zz_play_out(pg_temp.zz_pair('misere', 4))::text);
  exception when others then
    insert into zz_out(k, v) values ('misere 4', 'ERROR ' || sqlerrm);
  end;
  begin
    perform games_create_room((select token from zz_tokens where username = 'zz_test_a'), 'tictactoe', 3, 'ultimate');
    insert into zz_out(k, v) values ('ultimate for 3', 'allowed (wrong)');
  exception when others then
    insert into zz_out(k, v) values ('ultimate for 3', sqlerrm);
  end;
end $$;

do $$
begin
  raise exception 'RESULTS %', (select string_agg(k || ': ' || v, E'\n' order by n) from zz_out);
end $$;
