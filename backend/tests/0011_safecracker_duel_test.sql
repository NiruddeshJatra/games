-- Checks for 0011. Run 0010_round_ready.sql (until it is live), 0011_safecracker_duel.sql
-- and then this file in one transaction (one execute_sql call): the last statement
-- raises, so nothing is kept. The error text starts with PASSED, or FAILED: and the
-- failed checks.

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

-- An action by the player in this seat.
create function pg_temp.zz_act(p_match uuid, p_seat integer, p_move jsonb) returns jsonb language sql as $$
  select games_move(t.token, p_match, p_move) from match_seats s join players p on p.id = s.player_id
    join zz_tokens t on lower(t.username) = lower(p.username) where s.match_id = p_match and s.seat = p_seat $$;

create function pg_temp.zz_see(p_match uuid, p_seat integer) returns jsonb language sql as $$
  select v - 'id' from match_seats, lateral games_view(p_match, player_id) v
   where match_id = p_match and seat = p_seat $$;

-- Let the clock run out once.
create function pg_temp.zz_late(p_match uuid) returns void language plpgsql as $$
begin
  update matches set turn_started = now() - interval '28 seconds', turn_deadline = now() - interval '1 second'
   where id = p_match;
  perform games_advance(p_match);
end $$;

-- Rounds played by the computer characters under the Python rules (safe/duel.py): the cards on the
-- table, any liar calls ("l": seat, try), then both moves ("m": the clock ran out for the others).
-- md5 is of the reveal the Python rules gave.
create temp table zz_games(g jsonb);
insert into zz_games select * from jsonb_array_elements($json$[
  {"turns":[{"c":["first","outer","sum"],"1":{"ask":"outer"},"2":{"ask":"outer"}},{"c":["first","climb","sum"],"1":{"ask":"first"},"2":{"ask":"first"}},{"c":["last","climb","sum"],"1":{"guess":"6524","trick":"fake"},"2":{"guess":"2430","trick":"fake"}},{"c":["last","climb","sum"],"1":{"guess":"9240"},"2":{"guess":"1598"}},{"c":["last","climb","sum"],"l":[[2,3]],"1":{"guess":"9251"},"2":{"guess":"5897"}},{"c":["last","climb","sum"],"l":[[1,2]],"1":{"guess":"9273"},"2":{"guess":"5196"}}],"codes":["5190","9273"],"md5":"8fa1100b232cd8c225d07e87332061ce"},
  {"turns":[{"c":["big","climb","even"],"1":{"guess":"7152"},"2":{"ask":"big"}},{"c":["parity","climb","even"],"1":{"guess":"1029"},"2":{"guess":"4926"}},{"c":["parity","climb","even"],"l":[[1,0],[2,1]],"1":{"ask":"climb"},"m":1},{"c":["parity","sum","even"],"1":{"ask":"sum"},"2":{"guess":"8931"}},{"c":["parity","big","even"],"1":{"guess":"6914"},"2":{"guess":"4738"}},{"c":["parity","big","even"],"1":{"guess":"2918"},"2":{"guess":"2039"}}],"codes":["5136","2918"],"md5":"b73c324097e63546cecc52b1ae451639"},
  {"turns":[{"c":["sum","even","climb"],"1":{"ask":"sum"},"2":{"ask":"sum"}},{"c":["high","even","climb"],"1":{"ask":"climb"},"2":{"ask":"climb"}},{"c":["high","even","first"],"1":{"ask":"first"},"2":{"ask":"first"}},{"c":["high","even","outer"],"1":{"guess":"3769"},"2":{"guess":"5964","trick":"move","code":"2869"}},{"c":["high","even","outer"],"1":{"guess":"2869"},"2":{"guess":"6873"}}],"codes":["6873","3769"],"md5":"ecbfa3b14b61259acd5282833c7e13d0"},
  {"turns":[{"c":["high","climb","parity"],"1":{"ask":"parity"},"2":{"ask":"parity"}},{"c":["high","climb","sum"],"1":{"ask":"sum"},"m":1},{"c":["high","climb","spread"],"1":{"ask":"climb"},"2":{"guess":"5963","trick":"fake"}},{"c":["high","parity","spread"],"1":{"guess":"7235"},"2":{"guess":"1347"}},{"c":["high","parity","spread"],"1":{"guess":"5039","trick":"fake"},"2":{"guess":"3127"}},{"c":["high","parity","spread"],"l":[[1,3]],"1":{"guess":"7019"},"2":{"guess":"7149"}}],"codes":["3107","7019"],"md5":"0d5af5a7bf253e00d0fb10b824ff1eec"},
  {"turns":[{"c":["high","low","even"],"1":{"ask":"low"},"2":{"guess":"1958"}},{"c":["high","first","even"],"1":{"guess":"3046"},"2":{"guess":"2345"}},{"c":["high","first","even"],"l":[[1,1],[2,0]],"1":{"guess":"9650"},"2":{"ask":"first"}},{"c":["high","parity","even"],"1":{"guess":"6873"},"2":{"ask":"parity"}},{"c":["high","first","even"],"1":{"guess":"8163"},"2":{"ask":"first"}},{"c":["high","last","even"],"1":{"guess":"7563"},"2":{"guess":"3716"}}],"codes":["7394","8703"],"md5":"a34872ab95f2bfe0056075e13ec2039a"},
  {"turns":[{"c":["last","climb","spread"],"1":{"ask":"last"},"2":{"ask":"last"}},{"c":["high","climb","spread"],"1":{"guess":"5240"},"2":{"guess":"4370"}},{"c":["high","climb","spread"],"1":{"ask":"high"},"2":{"guess":"1307"}},{"c":["outer","climb","spread"],"1":{"guess":"1240","trick":"move","code":"6307"},"2":{"ask":"outer","trick":"move","code":"1240"}}],"codes":["5307","3240"],"md5":"c69f62321d582e1d0efc8f3097c354e6"},
  {"turns":[{"c":["climb","sum","first"],"1":{"guess":"5468"},"2":{"ask":"first"}},{"c":["climb","sum","outer"],"1":{"ask":"outer"},"2":{"ask":"climb"}},{"c":["parity","sum","first"],"l":[[1,0]],"1":{"guess":"3187"},"2":{"guess":"9624"}},{"c":["parity","sum","first"],"1":{"guess":"7093"},"2":{"guess":"3219"}},{"c":["parity","sum","first"],"1":{"ask":"parity"},"2":{"guess":"6485"}},{"c":["low","sum","first"],"1":{"guess":"3581"},"2":{"guess":"5867"}},{"c":["low","sum","first"],"2":{"ask":"low"}}],"codes":["8746","1325"],"md5":"a684c4650abf6c9938b319e937a5443f"},
  {"turns":[{"c":["high","sum","parity"],"1":{"ask":"sum"},"2":{"ask":"sum"}},{"c":["high","last","parity"],"1":{"ask":"last"},"2":{"ask":"last"}},{"c":["high","first","parity"],"1":{"ask":"parity","trick":"fake"},"2":{"guess":"4352","trick":"fake"}},{"c":["high","first","big"],"1":{"guess":"3627"},"2":{"guess":"6170"}},{"c":["high","first","big"],"l":[[2,2]],"1":{"guess":"1809"},"2":{"guess":"2561"}},{"c":["high","first","big"],"1":{"guess":"1845"},"2":{"guess":"1643"}},{"c":["high","first","big"],"l":[[1,3]],"1":{"guess":"3609"},"2":{"guess":"1634"}}],"codes":["1634","3609"],"md5":"75ae3fb792143bdfe66cd7737405f62d"},
  {"turns":[{"c":["spread","last","climb"],"1":{"ask":"climb"},"2":{"ask":"spread"}},{"c":["sum","last","spread"],"1":{"guess":"5081"},"2":{"guess":"1325"}},{"c":["sum","last","spread"],"l":[[1,1],[2,1]],"1":{"guess":"6194"},"m":1},{"c":["sum","last","spread"],"1":{"guess":"7690"},"m":1},{"c":["sum","last","spread"],"1":{"guess":"7692"},"2":{"guess":"4130"}},{"c":["sum","last","spread"],"1":{"guess":"7694"},"2":{"guess":"3682"}}],"codes":["5673","7698"],"md5":"a8902f2d88b5fa4caba4c9d5973563b7"},
  {"turns":[{"c":["first","spread","high"],"1":{"ask":"first"},"2":{"ask":"first"}},{"c":["low","spread","high"],"1":{"guess":"7203"},"2":{"guess":"8290"}},{"c":["low","spread","high"],"1":{"ask":"spread"},"2":{"guess":"9146"}},{"c":["low","outer","high"],"1":{"ask":"outer"},"2":{"ask":"outer","trick":"move","code":"7253"}},{"c":["low","spread","high"],"1":{"guess":"7253"},"2":{"guess":"3724"}}],"codes":["3724","7243"],"md5":"65411dca0577d1844df257a5047eed72"}
]$json$::jsonb);

do $$
declare g jsonb; t jsonb; l jsonb; st jsonb; r jsonb; k integer; n integer := 0;
begin
  for g in select z.g from zz_games z loop
    n := n + 1;
    st := games_duel_initial(1);
    st := games_duel_act(st, 1, jsonb_build_object('hide', g->'codes'->0));
    st := games_duel_act(st, 2, jsonb_build_object('hide', g->'codes'->1));
    for t in select * from jsonb_array_elements(g->'turns') loop
      st := st || jsonb_build_object('cards', t->'c');
      for l in select * from jsonb_array_elements(coalesce(t->'l', '[]')) loop
        st := games_duel_act(st, (l->>0)::integer, jsonb_build_object('liar', l->1));
      end loop;
      for k in 1 .. 2 loop
        if t ? k::text then st := games_duel_act(st, k, t->k::text); end if;
      end loop;
      if t ? 'm' then st := games_duel_late(st)->'state'; end if;
      if not games_duel_ready(st) then
        perform pg_temp.zz_check('game ' || n || ': a turn was not ready', false);
      end if;
      r := games_duel_settle(st, 0);
      st := r->'state';
      exit when r ? 'round';
    end loop;
    if md5((st->'reveal')::text) is distinct from g->>'md5' then
      insert into zz_out(k, v) values ('game ' || n, (st->'reveal')::text);
      perform pg_temp.zz_check('game ' || n || ' ends as in Python', false);
    end if;
  end loop;
end $$;

do $$
declare mid uuid; v jsonb; st jsonb; k integer; c text; first smallint;
begin
  insert into zz_tokens values
    ('zz_test_a', games_signup('zz_test_a', 'zz-pass-123')->>'token'),
    ('zz_test_b', games_signup('zz_test_b', 'zz-pass-123')->>'token'),
    ('zz_test_c', games_signup('zz_test_c', 'zz-pass-123')->>'token');

  -- the rules on their own
  perform pg_temp.zz_check('4536 codes', cardinality(games_duel_codes()) = 4536);
  perform pg_temp.zz_check('hints', games_duel_hint('7305', '7305') = 40 and games_duel_hint('7305', '5037') = 4
    and games_duel_hint('7305', '7350') = 22 and games_duel_hint('7305', '1246') = 0);
  perform pg_temp.zz_check('every card', (select string_agg(games_duel_ask(x, '7305'), ',' order by n)
    from unnest(games_duel_cards()) with ordinality u(x, n)) = '15,1,2,7,0,7,10,5,ooeo,ddu,9');
  perform pg_temp.zz_check('codes that are not allowed', not games_duel_valid('0123') and not games_duel_valid('1123')
    and not games_duel_valid('123') and not games_duel_valid(null) and games_duel_valid('1230'));

  -- a room, best of 3, and who may see what
  mid := pg_temp.zz_room('guess', array['zz_test_a', 'zz_test_b'], 'duel', 3);
  perform pg_temp.zz_check('a duel starts with both hiding', (select status = 'playing' and turn is null
    and state->>'phase' = 'hide' and (state->>'need')::int = 2 and turn_deadline - turn_started = interval '22 seconds'
    from matches where id = mid));
  perform pg_temp.zz_act(mid, 1, '{"hide": "7305"}');
  perform pg_temp.zz_check('a code is set once', pg_temp.zz_raises(
    format('select pg_temp.zz_act(%L, 1, ''{"hide": "1234"}'')', mid), 'your code is set'));
  v := pg_temp.zz_see(mid, 2);
  perform pg_temp.zz_check('the rival sees that you hid it, not what', v->'state'->'locked' = '[1]'
    and v::text not like '%7305%' and pg_temp.zz_see(mid, 1)->'mine'->>'code' = '7305');
  perform pg_temp.zz_act(mid, 2, '{"hide": "4812"}');
  update matches set state = state || '{"cards": ["sum", "high", "parity"]}' where id = mid;
  perform pg_temp.zz_check('the first turn has 25 seconds', (select state->>'phase' = 'play'
    and turn_deadline - turn_started = interval '27 seconds' from matches where id = mid));
  perform pg_temp.zz_act(mid, 1, '{"guess": "9876", "trick": "fake"}');
  v := pg_temp.zz_see(mid, 2);
  perform pg_temp.zz_check('a locked move and its trick stay secret', v->'state'->'locked' = '[1]'
    and v::text not like '%9876%' and v::text not like '%fake%' and not v->'state' ? 'secret'
    and pg_temp.zz_see(mid, 1)->'mine'->'move'->>'guess' = '9876');
  perform pg_temp.zz_check('no second move', pg_temp.zz_raises(
    format('select pg_temp.zz_act(%L, 1, ''{"guess": "1234"}'')', mid), 'you are locked in'));
  perform pg_temp.zz_check('a card that is not there', pg_temp.zz_raises(
    format('select pg_temp.zz_act(%L, 2, ''{"ask": "low"}'')', mid), 'that card is gone'));
  perform pg_temp.zz_check('nonsense is refused', pg_temp.zz_raises(
    format('select pg_temp.zz_act(%L, 2, ''{"guess": 12}'')', mid), 'four different digits%')
    and pg_temp.zz_raises(format('select pg_temp.zz_act(%L, 2, ''[1]'')', mid), 'that is not a move'));
  perform pg_temp.zz_act(mid, 2, '{"ask": "sum"}');
  v := pg_temp.zz_see(mid, 1); st := pg_temp.zz_see(mid, 2);
  perform pg_temp.zz_check('the answer is only for who asked', st->'mine'->'answers'->>'0' = '15'
    and v->'mine'->'answers' = '{}' and v->'state'->'tries'->'2' = '[{"t": 1, "k": "ask", "q": "sum"}]'
    and not v->'state'->'cards' @> '"sum"' and jsonb_array_length(v->'state'->'cards') = 3
    and (v->'state'->>'turn')::int = 2);
  perform pg_temp.zz_act(mid, 2, '{"guess": "7189"}');
  perform pg_temp.zz_act(mid, 1, '{"guess": "1234"}');
  v := pg_temp.zz_see(mid, 2);
  perform pg_temp.zz_check('a faked hint is wrong and not marked', v->'state'->'tries'->'2'->1->'h' <> '[1, 0]' and v::text not like '%fake%');
  perform pg_temp.zz_act(mid, 2, '{"liar": 1}');
  v := pg_temp.zz_see(mid, 1);
  perform pg_temp.zz_check('calling it shows the true hint and costs nothing', v->'state'->'tries'->'2'->1->'h' = '[1, 0]'
    and v->'state'->'liar'->'2'->>'right' = 'true' and (v->'state'->'left'->>'2')::int = 5);
  perform pg_temp.zz_check('one trick a round', pg_temp.zz_raises(
    format('select pg_temp.zz_act(%L, 1, ''{"guess": "1234", "trick": "fake"}'')', mid), 'one trick a round'));
  perform pg_temp.zz_check('a lock moves only where it fits', pg_temp.zz_raises(
    format('select pg_temp.zz_act(%L, 2, ''{"guess": "1234", "trick": "move", "code": "9305"}'')', mid), 'that code does not fit%'));

  -- a round ends: the break, the reveal, and "next round"
  perform pg_temp.zz_act(mid, 2, '{"guess": "9876"}');
  perform pg_temp.zz_act(mid, 1, '{"guess": "4812"}');
  st := (select state from matches where id = mid);
  perform pg_temp.zz_check('a cracked safe: reveal, score, a break', st->'reveal'->>'why' = 'crack'
    and st->'reveal'->'codes' = '{"1": "7305", "2": "4812"}' and st->'wins' = '{"1": 1, "2": 0}'
    and st->>'phase' = 'hide' and st->'ready' = '[]' and jsonb_array_length(st->'rounds') = 1
    and (select turn_started - now() = interval '16 seconds' and turn_deadline - now() = interval '38 seconds'
           from matches where id = mid));
  perform games_ready(pg_temp.zz_token('zz_test_a'), mid);
  perform games_ready(pg_temp.zz_token('zz_test_b'), mid);
  perform pg_temp.zz_check('both ready: it starts in a second', (select turn_started - now() = interval '1 second'
    and turn_deadline - now() = interval '23 seconds' from matches where id = mid));

  -- the clock
  perform pg_temp.zz_act(mid, 1, '{"hide": "7305"}');
  perform pg_temp.zz_late(mid);
  c := (select state->'secret'->'codes'->>'2' from matches where id = mid);
  perform pg_temp.zz_check('too slow to hide: a code is picked', games_duel_valid(c)
    and (select state->>'phase' = 'play' and turn_deadline > now() from matches where id = mid));
  update matches set state = jsonb_set(state, '{secret,codes,2}', '"4812"') where id = mid;
  for k in 1 .. 3 loop
    perform pg_temp.zz_act(mid, 1, '{"guess": "1235"}');
    perform pg_temp.zz_late(mid);
    if k = 2 then
      perform pg_temp.zz_check('a missed turn is a lost move', (select status = 'playing'
        and state->'tries'->'2'->1->>'k' = 'miss' and (state->'left'->>'2')::int = 5 and (state->'miss'->>'2')::int = 2
        from matches where id = mid));
    end if;
  end loop;
  perform pg_temp.zz_check('three in a row: out', (select status = 'over' and winner = 1 and end_reason = 'timeout'
    from matches where id = mid));

  -- a whole match, and a rematch of the same kind
  mid := pg_temp.zz_room('guess', array['zz_test_a', 'zz_test_b'], 'duel', 1);
  perform pg_temp.zz_act(mid, 1, '{"hide": "7305"}');
  perform pg_temp.zz_act(mid, 2, '{"hide": "4812"}');
  perform pg_temp.zz_act(mid, 1, '{"guess": "9876"}');
  perform pg_temp.zz_act(mid, 2, '{"guess": "7305"}');
  perform pg_temp.zz_check('best of 1 ends with the crack', (select status = 'over' and winner = 2
    and end_reason = 'normal' and state->'reveal'->>'why' = 'crack' from matches where id = mid));
  perform games_rematch(pg_temp.zz_token('zz_test_a'), mid);
  perform games_rematch(pg_temp.zz_token('zz_test_b'), mid);
  mid := (select next_match from matches where id = mid);
  perform pg_temp.zz_check('a rematch is a duel again', (select mode = 'duel' and best = 1 and turn is null
    and state->>'mode' = 'duel' from matches where id = mid));
  perform games_leave(pg_temp.zz_token('zz_test_a'), mid);
  perform pg_temp.zz_check('leaving gives them the match', (select status = 'over' and end_reason = 'resign'
    and winner = (select seat from match_seats where match_id = mid and out is null) from matches where id = mid));

  -- both gone
  mid := pg_temp.zz_room('guess', array['zz_test_a', 'zz_test_b'], 'duel', 1);
  for k in 1 .. 4 loop perform pg_temp.zz_late(mid); end loop;
  perform pg_temp.zz_check('nobody there: no winner', (select status = 'over' and winner = 0 and end_reason = 'abandoned'
    from matches where id = mid));

  -- who meets whom in a quick match
  perform pg_temp.zz_check('a duel is for two', pg_temp.zz_raises(
    format('select games_create_room(%L, ''guess'', 3, ''duel'', 3)', pg_temp.zz_token('zz_test_a')), 'a duel is for 2%'));
  v := games_quick_match(pg_temp.zz_token('zz_test_a'), 'guess', 2, 'duel');
  st := games_quick_match(pg_temp.zz_token('zz_test_b'), 'guess', 2);
  perform pg_temp.zz_check('an older app never meets a duel', v->>'mode' = 'duel' and st->>'mode' is null
    and st->>'id' <> v->>'id');

  -- classic: 20 seconds, a skip, and out after three
  mid := pg_temp.zz_room('guess', array['zz_test_a', 'zz_test_b', 'zz_test_c'], null, null);
  update matches set state = state || '{"secret": 40}' where id = mid;
  first := (select turn from matches where id = mid);
  perform pg_temp.zz_check('classic has 20 seconds', (select turn_deadline - turn_started = interval '22 seconds'
    from matches where id = mid));
  perform pg_temp.zz_late(mid);
  perform pg_temp.zz_check('too slow: the turn passes on', (select status = 'playing' and turn <> first
    and (state->'miss'->>first::text)::int = 1 from matches where id = mid)
    and not exists (select 1 from match_seats where match_id = mid and out is not null));
  update matches set turn = first where id = mid;
  perform pg_temp.zz_act(mid, first, '{"guess": 50}');
  perform pg_temp.zz_check('a guess clears the missed turns', (select (state->'miss'->>first::text)::int = 0
    and turn_deadline - turn_started = interval '22 seconds' from matches where id = mid));
  for k in 1 .. 3 loop
    update matches set turn = first where id = mid;
    perform pg_temp.zz_late(mid);
  end loop;
  perform pg_temp.zz_check('three in a row: out, the rest play on', (select status = 'playing' and turn <> first
    from matches where id = mid) and (select out = 'timeout' from match_seats where match_id = mid and seat = first));

  -- the other games still start and move
  mid := pg_temp.zz_room('tictactoe', array['zz_test_a', 'zz_test_b'], 'classic', null);
  first := (select turn from matches where id = mid);
  perform pg_temp.zz_act(mid, first, '{"cell": 4}');
  perform pg_temp.zz_check('Tic Tac Toe moves on', (select turn <> first and turn_deadline - turn_started = interval '12 seconds'
    from matches where id = mid));
  mid := pg_temp.zz_room('dots', array['zz_test_a', 'zz_test_b'], 'classic', 3);
  first := (select turn from matches where id = mid);
  perform pg_temp.zz_act(mid, first, '{"edge": 0}');
  perform pg_temp.zz_check('Dots moves on', (select turn <> first and best = 3 from matches where id = mid));

  perform pg_temp.zz_check('only client functions are open to the app',
    has_function_privilege('anon', 'public.games_move(text,uuid,jsonb)', 'execute')
    and not exists (select 1 from pg_proc p where p.pronamespace = 'public'::regnamespace
                     and (p.proname like 'games\_duel\_%' or p.proname = 'games_guess_skip')
                     and has_function_privilege('anon', p.oid, 'execute')));
end $$;

do $$
begin
  raise exception '% %', (select case when count(*) = 0 then 'PASSED' else 'FAILED: ' || string_agg(what, '; ' order by n) end
                          from zz_bad),
    E'\n' || coalesce((select string_agg(k || ': ' || v, E'\n' order by n) from zz_out), '');
end $$;
