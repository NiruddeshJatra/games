-- Checks for 0009. Run 0009_dots_modes.sql and then this file in one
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

-- A started Dots room for these players, in this mode and series length.
create function pg_temp.zz_dots(p_users text[], p_mode text, p_best integer default 1) returns uuid
language plpgsql as $$
declare v jsonb; k integer;
begin
  v := games_create_room(pg_temp.zz_token(p_users[1]), 'dots', array_length(p_users, 1), p_mode, p_best);
  for k in 2 .. array_length(p_users, 1) loop
    perform games_join_room(pg_temp.zz_token(p_users[k]), 'dots', v->>'code');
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

do $$
declare mid uuid; v jsonb; st jsonb; b jsonb; s smallint; k integer; e integer; ok boolean; r record;
begin
  insert into zz_tokens values
    ('zz_test_a', games_signup('zz_test_a', 'zz-pass-123')->>'token'),
    ('zz_test_b', games_signup('zz_test_b', 'zz-pass-123')->>'token'),
    ('zz_test_c', games_signup('zz_test_c', 'zz-pass-123')->>'token'),
    ('zz_test_d', games_signup('zz_test_d', 'zz-pass-123')->>'token');

  -- ── modes, rooms and quick match ──
  perform pg_temp.zz_check('teams needs 4 players',
    pg_temp.zz_raises($q$select games_check_mode('dots', 'teams', 2)$q$, 'that board is not open%')
    and games_check_mode('dots', 'teams', 4) = 'teams' and games_check_mode('dots', 'tools', 2) = 'tools');
  perform pg_temp.zz_check('best of 2 is refused',
    pg_temp.zz_raises(format($q$select games_create_room(%L, 'dots', 2, 'classic', 2)$q$,
                             pg_temp.zz_token('zz_test_a')), 'pick best of%'));

  v := games_create_room(pg_temp.zz_token('zz_test_a'), 'dots', 2);           -- an old client's call
  perform games_join_room(pg_temp.zz_token('zz_test_b'), 'dots', v->>'code');
  mid := (v->>'id')::uuid;
  st := (select state from matches where id = mid);
  perform pg_temp.zz_check('an old call gets classic, best of 1, 15 s',
    (select mode = 'classic' and best = 1 and status = 'playing' from matches where id = mid)
    and st->>'mode' = 'classic' and (st->>'need')::int = 1 and (st->>'maxr')::int = 1
    and (st->>'clock')::int = 15 and st->>'phase' = 'play' and (st->>'n')::int = 4
    and (select turn_deadline - turn_started from matches where id = mid) = interval '17 seconds');
  perform games_leave(pg_temp.zz_token('zz_test_a'), mid);

  perform pg_temp.zz_check('quick match has classic and the week only',
    pg_temp.zz_raises(format($q$select games_quick_match(%L, 'dots', 2, 'tools')$q$,
                             pg_temp.zz_token('zz_test_c')), 'quick match has classic%'));
  v := games_quick_match(pg_temp.zz_token('zz_test_c'), 'dots', 2, games_dots_week());
  perform pg_temp.zz_check('the week''s board is in quick match',
    (select mode from matches where id = (v->>'id')::uuid) = games_dots_week());
  perform games_leave(pg_temp.zz_token('zz_test_c'), (v->>'id')::uuid);

  -- ── boards ──
  for k in 1 .. 8 loop
    b := games_dots_board('shapes', 2);
    if (b->>'n')::int <> 5 or position('#' in b->>'boxes') = 0 then
      perform pg_temp.zz_check('a shaped page is 5x5 with cuts: ' || b::text, false);
    end if;
    for e in 0 .. length(b->>'lines') - 1 loop
      ok := not exists (select 1 from unnest(games_dots_boxes(5, e)) x where substr(b->>'boxes', x + 1, 1) <> '#');
      if (substr(b->>'lines', e + 1, 1) = '#') <> ok then
        perform pg_temp.zz_check('a line is cut exactly when all its boxes are: ' || b::text, false);
      end if;
    end loop;
  end loop;
  b := games_dots_board('gold', 4);
  perform pg_temp.zz_check('gold: 6 mirrored boxes for 4 players',
    jsonb_array_length(b->'gold') = 6
    and not exists (select 1 from jsonb_array_elements_text(b->'gold') g
                     where not (b->'gold') @> to_jsonb(35 - g::int)));
  b := games_dots_board('inked', 2);
  perform pg_temp.zz_check('pre-drawn: 3 mirrored pairs',
    length(b->>'lines') - length(replace(b->>'lines', '~', '')) = 6
    and not exists (select 1 from generate_series(0, 39) x where substr(b->>'lines', x + 1, 1) = '~'
                       and substr(b->>'lines', games_dots_mirror(4, x) + 1, 1) <> '~'));
  perform pg_temp.zz_check('blitz is 5 s and misère is marked',
    (games_dots_board('blitz', 2)->>'clock')::int = 5 and (games_dots_board('misere', 3)->>'misere')::boolean);

  -- ── moves ──
  st := '{"n": 2, "lines": "2#22..2.#...", "boxes": ".#..", "phase": "play", "secret": {"cards": {}, "blots": {}}}';
  v := games_dots_apply(st, 1::smallint, '{"edge": 7}');
  perform pg_temp.zz_check('a cut box is never taken by its one live side',
    v->'state'->>'boxes' = '1#..' and (v->>'again')::boolean);

  st := '{"n": 2, "lines": "2.2...2.....", "boxes": "....", "phase": "play", "secret": {"cards": {}, "blots": {"2": 0}}}';
  v := games_dots_apply(st, 1::smallint, '{"edge": 7}');
  perform pg_temp.zz_check('closing a blot: nobody''s box and the turn ends',
    v->'state'->>'boxes' = 'x...' and not (v->>'again')::boolean);

  st := '{"n": 2, "lines": "..2.2....2..", "boxes": "11.1", "phase": "play", "cards_done": {},
          "secret": {"cards": {"1": ["O", "I"]}, "blots": {}}}';
  v := games_dots_apply(st, 1::smallint, '{"edge": 10}');
  perform pg_temp.zz_check('a finished blueprint is marked done, once',
    v->'state'->'cards_done' = '{"1": ["O"]}' and (v->>'done')::boolean
    and games_dots_points(v->'state', 1::smallint) = 7);

  perform pg_temp.zz_check('gold and highlighted boxes are worth 2',
    games_dots_points('{"boxes": "11..", "gold": [0], "hl": [], "cards_done": {}}', 1::smallint) = 3
    and games_dots_points('{"boxes": "11..", "gold": [0], "hl": [1], "cards_done": {}}', 1::smallint) = 4);

  st := '{"n": 2, "lines": "1...........", "boxes": "....", "phase": "play", "hl": [], "gold": [],
          "tools": {"1": {"eraser": true, "highlight": true}}, "secret": {"cards": {}, "blots": {}}}';
  v := games_dots_apply(st, 1::smallint, '{"tool": "eraser", "edge": 0}');
  perform pg_temp.zz_check('the eraser rubs out an open box''s line, once',
    v->'state'->>'lines' = '............' and not (v->'state'->'tools'->'1'->>'eraser')::boolean
    and v->>'tool' = 'eraser'
    and pg_temp.zz_raises(format($q$select games_dots_apply(%L::jsonb, 1::smallint, '{"tool": "eraser", "edge": 0}')$q$,
                                 v->>'state'), 'you have no eraser%'));
  perform pg_temp.zz_check('the eraser leaves a taken box alone',
    pg_temp.zz_raises(format($q$select games_dots_apply(%L::jsonb, 1::smallint, '{"tool": "eraser", "edge": 0}')$q$,
                             (st || '{"boxes": "1..."}')::text), 'rub out a line%'));
  v := games_dots_apply(st, 1::smallint, '{"tool": "highlight", "box": 2}');
  perform pg_temp.zz_check('the highlighter marks an open box, once',
    v->'state'->'hl' = '[2]'
    and pg_temp.zz_raises(format($q$select games_dots_apply(%L::jsonb, 1::smallint, '{"tool": "highlight", "box": 3}')$q$,
                                 v->>'state'), 'you have no highlight%'));

  perform pg_temp.zz_check('hard leaves the last two when a long chain is to come',
    games_dots_hard('22##22##22222222####2..#######.....#####', '..######....####', 4) = 22
    and games_dots_hard('22##22##22##22######2..#######...#######', '..######..######', 4) = 21
    and games_dots_hard('22##22##22222222####2..#######.....#####', '..######....####', 4, false) = 21);

  -- ── blot phase ──
  mid := pg_temp.zz_dots(array['zz_test_a', 'zz_test_b'], 'blots');
  perform pg_temp.zz_check('blots: everyone picks first, in turn',
    (select state->>'phase' = 'blot' and turn = 1 from matches where id = mid)
    and pg_temp.zz_raises(format($q$select games_move(%L, %L, '{"edge": 0}')$q$, pg_temp.zz_turn_token(mid), mid),
                          'blot a box first%'));
  perform games_move(pg_temp.zz_turn_token(mid), mid, '{"blot": 0}');
  perform pg_temp.zz_check('the second player picks next', (select turn = 2 from matches where id = mid));
  v := games_move(pg_temp.zz_turn_token(mid), mid, '{"blot": 0}');
  perform pg_temp.zz_check('then play starts with the starter, blots hidden but each sees their own',
    (select state->>'phase' = 'play' and turn = 1 from matches where id = mid)
    and not (v->'state' ? 'secret') and (v->'mine'->>'blot')::int = 0);
  perform games_leave(pg_temp.zz_token('zz_test_a'), mid);

  -- ── views ──
  mid := pg_temp.zz_dots(array['zz_test_a', 'zz_test_b'], 'blueprints');
  v := games_poll(pg_temp.zz_token('zz_test_b'), mid);
  perform pg_temp.zz_check('blueprints: your two cards in mine, nobody else''s',
    jsonb_array_length(v->'mine'->'cards') = 2 and not (v->'state' ? 'secret') and v->>'mode' = 'blueprints');
  perform games_leave(pg_temp.zz_token('zz_test_a'), mid);

  -- ── timeouts ──
  mid := pg_temp.zz_dots(array['zz_test_a', 'zz_test_b'], 'classic');
  s := (select turn from matches where id = mid);
  for k in 1 .. 3 loop
    update matches set turn = s, turn_deadline = now() - interval '1 second' where id = mid;
    perform games_advance(mid);
    if k = 1 then
      st := (select state from matches where id = mid);
      perform pg_temp.zz_check('time up: a line is drawn for you and it counts as a miss',
        length(st->>'lines') - length(replace(st->>'lines', s::text, '')) = 1
        and (st->'miss'->>s::text)::int = 1
        and (select out is null from match_seats where match_id = mid and seat = s));
    end if;
  end loop;
  perform pg_temp.zz_check('three misses in a row: out, and the other player wins',
    (select out = 'timeout' from match_seats where match_id = mid and seat = s)
    and (select status = 'over' and winner <> s from matches where id = mid));

  mid := pg_temp.zz_dots(array['zz_test_a', 'zz_test_b'], 'classic');
  s := (select turn from matches where id = mid);
  update matches set turn_deadline = now() - interval '1 second' where id = mid;
  perform games_advance(mid);
  update matches set turn = s where id = mid;
  perform games_move(pg_temp.zz_turn_token(mid), mid,
    jsonb_build_object('edge', (select position('.' in state->>'lines') - 1 from matches where id = mid)));
  perform pg_temp.zz_check('a move of your own clears the misses',
    (select (state->'miss'->>s::text)::int = 0 from matches where id = mid));
  perform games_leave(pg_temp.zz_token('zz_test_a'), mid);

  -- ── early finish ──
  mid := pg_temp.zz_dots(array['zz_test_a', 'zz_test_b'], 'classic');
  st := (select state from matches where id = mid);
  perform pg_temp.zz_check('the leader can''t be caught: 9 of 16 settles it, 8 does not',
    games_dots_settled(mid, st || '{"boxes": "111111111......."}')
    and not games_dots_settled(mid, st || '{"boxes": "11111111........"}'));
  perform games_leave(pg_temp.zz_token('zz_test_a'), mid);

  -- ── misère ──
  mid := pg_temp.zz_dots(array['zz_test_a', 'zz_test_b'], 'misere');
  update matches set state = state || '{"boxes": "1112222222222222"}' where id = mid;
  perform games_dots_end_round(mid, now());
  perform pg_temp.zz_check('misère: fewest points wins',
    (select status = 'over' and winner = 1 from matches where id = mid));

  -- ── series ──
  mid := pg_temp.zz_dots(array['zz_test_a', 'zz_test_b'], 'gold', 3);
  update matches set state = state || '{"boxes": "1111111111111111"}' where id = mid;
  perform games_dots_end_round(mid, now());
  st := (select state from matches where id = mid);
  perform pg_temp.zz_check('best of 3: round 2 on a new board after a 4 s pause',
    (select status = 'playing' and turn_started > now() + interval '3 seconds' from matches where id = mid)
    and (st->>'round')::int = 2 and st->'wins' = '{"1": 1}' and position('1' in st->>'boxes') = 0
    and (st->'prev'->>'winner')::int = 1 and st->'prev' ? 'cards' and (st->'pts'->>'1')::int > 16);
  update matches set state = state || '{"boxes": "1111111111111111"}' where id = mid;
  perform games_dots_end_round(mid, now());
  perform pg_temp.zz_check('two round wins take a best of 3',
    (select status = 'over' and winner = 1 from matches where id = mid));

  mid := pg_temp.zz_dots(array['zz_test_a', 'zz_test_b'], 'mixed', 5);
  st := (select state from matches where id = mid);
  perform pg_temp.zz_check('mixed: eight boards in a shuffled order, best of 5 needs 3',
    jsonb_array_length(st->'schedule') = 8 and st->>'rmode' = st->'schedule'->>0 and (st->>'need')::int = 3
    and (st->>'maxr')::int = 7);
  perform games_leave(pg_temp.zz_token('zz_test_a'), mid);

  -- ── teams ──
  create temp table zz_before as select player_id, rating, played from game_stats where game = 'dots';
  mid := pg_temp.zz_dots(array['zz_test_a', 'zz_test_b', 'zz_test_c', 'zz_test_d'], 'teams');
  st := (select state from matches where id = mid);
  perform pg_temp.zz_check('teams: 6x6, classic rounds',
    (st->>'teams')::boolean and st->>'rmode' = 'classic' and (st->>'n')::int = 6);
  update matches set state = state || jsonb_build_object('boxes', repeat('13', 18)) where id = mid;
  perform games_dots_end_round(mid, now());
  perform pg_temp.zz_check('teams: partners'' boxes add up; the team wins as seat 1; nothing is rated',
    (select status = 'over' and winner = 1 from matches where id = mid)
    and not exists (select 1 from game_stats g join zz_before z using (player_id)
                     where g.game = 'dots' and (g.rating <> z.rating or g.played <> z.played)));

  mid := pg_temp.zz_dots(array['zz_test_a', 'zz_test_b', 'zz_test_c', 'zz_test_d'], 'teams');
  for k in 1 .. 2 loop
    perform games_knock_out(mid, k::smallint, 'resign', now());
  end loop;
  perform games_knock_out(mid, 4::smallint, 'resign', now());
  perform pg_temp.zz_check('teams: when one player is left, their team wins (seat 3 is team 1)',
    (select status = 'over' and winner = 1 from matches where id = mid));

  -- ── computer seats ──
  v := games_create_room(pg_temp.zz_token('zz_test_a'), 'dots', 3, 'tools');
  perform games_join_room(pg_temp.zz_token('zz_test_b'), 'dots', v->>'code');
  perform games_start_now(pg_temp.zz_token('zz_test_a'), (v->>'id')::uuid);
  mid := (v->>'id')::uuid;
  update matches set turn = (select seat from match_seats where match_id = mid and bot),
                     turn_started = now() - interval '2 seconds' where id = mid;
  perform games_advance(mid);
  st := (select state from matches where id = mid);
  perform pg_temp.zz_check('the computer plays its line on a tools board',
    (select status from matches where id = mid) = 'playing'
    and length(replace(st->>'lines', '.', '')) >= 1);

  perform pg_temp.zz_check('only client functions are open to the app',
    has_function_privilege('anon', 'public.games_create_room(text,text,integer,text,integer)', 'execute')
    and has_function_privilege('anon', 'public.games_quick_match(text,text,integer,text)', 'execute')
    and not has_function_privilege('anon', 'public.games_dots_apply(jsonb,smallint,jsonb)', 'execute')
    and not has_function_privilege('anon', 'public.games_dots_end_round(uuid,timestamptz)', 'execute'));
end $$;

do $$
begin
  raise exception '% %', (select case when count(*) = 0 then 'PASSED' else 'FAILED: ' || string_agg(what, '; ' order by n) end
                          from zz_bad),
    E'\n' || coalesce((select string_agg(k || ': ' || v, E'\n' order by n) from zz_out), '');
end $$;
