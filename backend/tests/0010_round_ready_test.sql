-- Checks for 0010. Run 0010_round_ready.sql and then this file in one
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

-- A started room for these players.
create function pg_temp.zz_room(p_game text, p_users text[], p_mode text, p_best integer default 1) returns uuid
language plpgsql as $$
declare v jsonb; k integer;
begin
  v := games_create_room(pg_temp.zz_token(p_users[1]), p_game, array_length(p_users, 1), p_mode, p_best);
  for k in 2 .. array_length(p_users, 1) loop
    perform games_join_room(pg_temp.zz_token(p_users[k]), p_game, v->>'code');
  end loop;
  return (v->>'id')::uuid;
end $$;

-- The token of whoever is on turn.
create function pg_temp.zz_turn_token(p_match uuid) returns text language sql as $$
  select t.token from matches m join match_seats s on s.match_id = m.id and s.seat = m.turn
    join players p on p.id = s.player_id join zz_tokens t on lower(t.username) = lower(p.username)
   where m.id = p_match $$;

create function pg_temp.zz_raises(p_sql text, p_like text) returns boolean language plpgsql as $$
begin
  execute p_sql;
  return false;
exception when others then
  return sqlerrm like p_like;
end $$;

-- One move by whoever is on turn, taking this many seconds.
create function pg_temp.zz_play(p_match uuid, p_move jsonb, p_seconds integer default 4) returns void language plpgsql as $$
begin
  update matches set turn_started = now() - make_interval(secs => p_seconds) where id = p_match;
  perform games_move(pg_temp.zz_turn_token(p_match), p_match, p_move);
end $$;

-- Seconds until the turn on the board begins.
create function pg_temp.zz_wait(p_match uuid) returns numeric language sql as $$
  select extract(epoch from turn_started - now()) from matches where id = p_match $$;

do $$
declare mid uuid; v jsonb; st jsonb; r jsonb; k integer; first smallint; seat_c smallint;
begin
  insert into zz_tokens values
    ('zz_test_a', games_signup('zz_test_a', 'zz-pass-123')->>'token'),
    ('zz_test_b', games_signup('zz_test_b', 'zz-pass-123')->>'token'),
    ('zz_test_c', games_signup('zz_test_c', 'zz-pass-123')->>'token'),
    ('zz_test_d', games_signup('zz_test_d', 'zz-pass-123')->>'token');

  -- ── Tic Tac Toe: the log of a round, and both ready ──
  mid := pg_temp.zz_room('tictactoe', array['zz_test_a', 'zz_test_b'], 'classic', null);
  first := (select turn from matches where id = mid);
  perform pg_temp.zz_play(mid, '{"cell": 0}');
  perform pg_temp.zz_play(mid, '{"cell": 3}');
  perform pg_temp.zz_play(mid, '{"cell": 1}', 7);
  perform pg_temp.zz_play(mid, '{"cell": 4}');
  v := games_poll(pg_temp.zz_token('zz_test_a'), mid);
  perform pg_temp.zz_check('the tally is not in the view', not v->'state' ? 'tally' and not v->'state' ? 'secret');
  perform pg_temp.zz_play(mid, '{"cell": 2}');
  st := (select state from matches where id = mid);
  r := st->'rounds'->0;
  perform pg_temp.zz_check('the round is logged: ' || coalesce(r::text, 'nothing'),
    jsonb_array_length(st->'rounds') = 1 and (r->>'w')::int = first and (r->>'s')::int = 4
    and r->'mv' = jsonb_build_object(first::text, 3, (3 - first)::text, 2)
    and (r->'slow'->>first::text)::numeric = 7 and (r->'slow'->>(3 - first)::text)::numeric = 4
    and not st ? 'tally' and not r ? 'g' and not r ? 'miss');
  perform pg_temp.zz_check('a break of 16 s with nobody ready',
    st->'ready' = '[]' and pg_temp.zz_wait(mid) = 16);
  v := games_ready(pg_temp.zz_token('zz_test_a'), mid);
  v := games_ready(pg_temp.zz_token('zz_test_a'), mid);
  perform pg_temp.zz_check('one ready, pressed twice: still waiting',
    v->'state'->'ready' = jsonb_build_array(v->'you') and (v->>'starts_ms')::int = 16000 and pg_temp.zz_wait(mid) = 16);
  v := games_ready(pg_temp.zz_token('zz_test_b'), mid);
  perform pg_temp.zz_check('both ready: it starts in a second, with a full clock',
    not v->'state' ? 'ready' and pg_temp.zz_wait(mid) = 1 and (v->>'starts_ms')::int = 1000
    and (select turn_deadline - turn_started from matches where id = mid) = interval '12 seconds');
  k := (v->>'version')::int;
  v := games_ready(pg_temp.zz_token('zz_test_b'), mid);
  perform pg_temp.zz_check('ready again after the start changes nothing',
    (v->>'version')::int = k and pg_temp.zz_wait(mid) = 1);
  perform pg_temp.zz_check('ready needs a seat in the match',
    pg_temp.zz_raises(format('select games_ready(%L, %L)', pg_temp.zz_token('zz_test_c'), mid), 'not your match%'));

  -- ── an early move (an older app) starts the round ──
  perform games_ttt_end_round(mid, 0::smallint, now());
  perform pg_temp.zz_check('a round nobody moved in is logged too',
    (select jsonb_array_length(state->'rounds') = 2 and (state->'rounds'->1->>'w')::int = 0
            and (state->'rounds'->1->>'s')::int = 0 from matches where id = mid));
  perform games_move(pg_temp.zz_turn_token(mid), mid, '{"cell": 8}');
  perform pg_temp.zz_check('an early move ends the break',
    (select not state ? 'ready' and turn_started = now() from matches where id = mid));

  -- ── nobody presses: nothing happens before the 16 s, then play goes on ──
  perform games_ttt_end_round(mid, 0::smallint, now());
  perform games_advance(mid);
  perform pg_temp.zz_check('the break is not a missed turn', pg_temp.zz_wait(mid) = 16);
  perform games_ttt_end_round(mid, 0::smallint, now() - interval '20 seconds');
  perform games_advance(mid);
  perform pg_temp.zz_check('after it the clock runs as ever', pg_temp.zz_wait(mid) = -4
    and (select turn_deadline - turn_started from matches where id = mid) = interval '12 seconds');

  -- ── Dots: chains, a leaver during the break, the last round of a match ──
  mid := pg_temp.zz_room('dots', array['zz_test_a', 'zz_test_b', 'zz_test_c'], 'classic', 3);
  first := (select turn from matches where id = mid);
  update matches set state = state || jsonb_build_object('n', 2, 'lines', '2222222.22.2', 'boxes', '....') where id = mid;
  st := (select state from matches where id = mid);
  for k in 0 .. 11 loop                      -- draw what is left; whoever closes boxes goes again
    exit when (select state ? 'ready' from matches where id = mid);
    if substr((select state->>'lines' from matches where id = mid), k + 1, 1) = '.' then
      perform pg_temp.zz_play(mid, jsonb_build_object('edge', k));
    end if;
  end loop;
  st := (select state from matches where id = mid);
  r := st->'rounds'->0;
  perform pg_temp.zz_check('Dots logs who took boxes and when: ' || coalesce(r::text, 'nothing'),
    jsonb_array_length(r->'g') >= 1 and not exists (
      select 1 from jsonb_each_text(st->'prev'->'points') p
       where p.value::int <> coalesce((select sum((g->>1)::int) from jsonb_array_elements(r->'g') g where g->>0 = p.key), 0)));
  perform games_ready(pg_temp.zz_token('zz_test_a'), mid);
  perform games_ready(pg_temp.zz_token('zz_test_b'), mid);
  perform pg_temp.zz_check('two of three ready: waiting', pg_temp.zz_wait(mid) = 16);
  seat_c := (select seat from match_seats where match_id = mid and player_id = pg_temp.zz_id('zz_test_c'));
  update matches set turn = seat_c where id = mid;
  perform games_leave(pg_temp.zz_token('zz_test_c'), mid);
  perform pg_temp.zz_check('the third left: nobody waits for them',
    (select status = 'playing' and turn <> seat_c and not state ? 'ready'
            and turn_deadline - turn_started = interval '17 seconds' from matches where id = mid)
    and pg_temp.zz_wait(mid) = 1);
  perform games_dots_end_round(mid, now());
  update matches set turn = (select min(seat) from match_seats where match_id = mid and out is null) where id = mid;
  perform games_leave(pg_temp.zz_turn_token(mid), mid);
  perform pg_temp.zz_check('one left: the match ends, the log stays',
    (select status = 'over' and jsonb_array_length(state->'rounds') = 2 from matches where id = mid));

  mid := pg_temp.zz_room('dots', array['zz_test_a', 'zz_test_b', 'zz_test_c'], 'classic', 3);
  perform games_dots_end_round(mid, now());
  update matches set turn = (select seat from match_seats where match_id = mid and player_id = pg_temp.zz_id('zz_test_c'))
   where id = mid;
  perform games_leave(pg_temp.zz_token('zz_test_c'), mid);
  perform pg_temp.zz_check('the one on turn leaves in the break: the break goes on',
    pg_temp.zz_wait(mid) = 16 and (select state->'ready' = '[]' from matches where id = mid));

  -- ── Guess: closest misses, and the winning round is logged too ──
  mid := pg_temp.zz_room('guess', array['zz_test_a', 'zz_test_b'], null, null);
  first := (select turn from matches where id = mid);
  for k in 1 .. 3 loop
    update matches set turn = first, state = state || '{"secret": 40}' where id = mid;
    perform pg_temp.zz_play(mid, '{"guess": 50}');
    perform pg_temp.zz_play(mid, '{"guess": 20}');
    perform pg_temp.zz_play(mid, '{"guess": 43}');
    perform pg_temp.zz_play(mid, '{"guess": 39}');
    if k = 1 then
      perform pg_temp.zz_check('guess: no break inside a round', pg_temp.zz_wait(mid) = 0);
    end if;
    perform pg_temp.zz_play(mid, '{"guess": 40}');
    if k = 1 then
      perform pg_temp.zz_check('guess: a break after a cracked safe',
        pg_temp.zz_wait(mid) = 16 and (select state->'ready' = '[]' from matches where id = mid));
    end if;
  end loop;
  r := (select state->'rounds' from matches where id = mid);
  perform pg_temp.zz_check('guess: all three rounds, with closest misses: ' || coalesce(r::text, 'nothing'),
    (select status = 'over' and winner = first from matches where id = mid) and jsonb_array_length(r) = 3
    and r->2->'miss' = jsonb_build_object(first::text, 3, (3 - first)::text, 1)
    and r->2->'mv' = jsonb_build_object(first::text, 3, (3 - first)::text, 2));
  v := games_poll(pg_temp.zz_token('zz_test_a'), mid);
  perform pg_temp.zz_check('a finished match has nothing to wait for', (v->>'starts_ms')::int = 0);

  perform pg_temp.zz_check('only client functions are open to the app',
    has_function_privilege('anon', 'public.games_ready(text,uuid)', 'execute')
    and has_function_privilege('anon', 'public.games_poll(text,uuid)', 'execute')
    and not has_function_privilege('anon', 'public.games_ready_go(uuid)', 'execute')
    and not has_function_privilege('anon', 'public.games_note_move(uuid,smallint,jsonb,timestamptz)', 'execute')
    and not has_function_privilege('anon', 'public.games_round_log(jsonb,smallint,timestamptz)', 'execute'));
end $$;

do $$
begin
  raise exception '% %', (select case when count(*) = 0 then 'PASSED' else 'FAILED: ' || string_agg(what, '; ' order by n) end
                          from zz_bad),
    E'\n' || coalesce((select string_agg(k || ': ' || v, E'\n' order by n) from zz_out), '');
end $$;
