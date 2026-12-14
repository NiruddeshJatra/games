-- 0006: Guess the Number and Snake online, for 2-4 players.
--
-- Guess the Number: the safe hides 1..100. Players take turns; a guess must
-- be inside the range still open; everyone sees higher/lower. Whoever cracks
-- it wins the round; first to 3 rounds wins the match. The starter rotates
-- each round. The secret is in `state` but games_view never sends it; the
-- cracked number is shown in `reveal`.
--
-- Snake: one player's device (the host: the first person still in, by join
-- time) runs the board and sends it to the others over Supabase Realtime.
-- The server only seats players, knocks out anyone who stops polling for
-- 15 s, and takes the result from the host (games_snake_end).

create or replace function public.games_initial_state(p_game text, p_seats integer) returns jsonb
language plpgsql volatile set search_path = public as $$
declare
  v_n integer; v_marks jsonb := '{}'::jsonb; v_wins jsonb := '{}'::jsonb; k integer;
begin
  if p_game = 'tictactoe' then
    -- seat 1 moves first and draws X, then O, triangle (T), square (S)
    v_n := games_board_size(p_seats);
    for k in 1 .. p_seats loop
      v_marks := v_marks || jsonb_build_object(k::text, (array['X','O','T','S'])[k]);
    end loop;
    return jsonb_build_object('n', v_n, 'board', repeat('.', v_n * v_n), 'marks', v_marks,
                              'last', null, 'line', null);
  end if;
  if p_game = 'dots' then
    v_n := p_seats + 2;
    for k in 1 .. p_seats loop
      v_marks := v_marks || jsonb_build_object(k::text, (array['blue','red','green','purple'])[k]);
    end loop;
    return jsonb_build_object('n', v_n, 'lines', repeat('.', 2 * v_n * (v_n + 1)),
                              'boxes', repeat('.', v_n * v_n), 'marks', v_marks, 'last', null);
  end if;
  if p_game = 'guess' then
    for k in 1 .. p_seats loop
      v_marks := v_marks || jsonb_build_object(k::text, (array['red','blue','green','purple'])[k]);
      v_wins := v_wins || jsonb_build_object(k::text, 0);
    end loop;
    return jsonb_build_object('lo', 1, 'hi', 100, 'secret', 1 + floor(random() * 100)::integer,
                              'round', 1, 'need', 3, 'wins', v_wins, 'starter', 1,
                              'log', '[]'::jsonb, 'reveal', null, 'marks', v_marks);
  end if;
  if p_game = 'snake' then
    for k in 1 .. p_seats loop
      v_marks := v_marks || jsonb_build_object(k::text, (array['solid','hollow','striped','dotted'])[k]);
    end loop;
    return jsonb_build_object('marks', v_marks);
  end if;
  raise exception 'game % is not online yet', p_game using errcode = 'P0001', hint = 'match';
end $$;

-- Applies one move. Returns {state, result, again, done, newround}.
create or replace function public.games_apply(p_game text, p_state jsonb, p_seat smallint, p_move jsonb) returns jsonb
language plpgsql volatile set search_path = public as $$
declare
  v_n integer; v_board text; v_cell integer; v_mark text; v_state jsonb; v_line integer[];
  v_lines text; v_boxes text; v_edge integer; b integer; v_got integer := 0;
  v_g integer; v_lo integer; v_hi integer; v_secret integer; v_wins integer; v_r text;
begin
  if p_game = 'tictactoe' then
    v_n := (p_state->>'n')::integer;
    v_board := p_state->>'board';
    v_cell := case when jsonb_typeof(p_move->'cell') = 'number' then (p_move->>'cell')::integer end;
    if v_cell is null or v_cell < 0 or v_cell >= v_n * v_n then
      raise exception 'bad move' using errcode = 'P0001', hint = 'move';
    end if;
    if substr(v_board, v_cell + 1, 1) <> '.' then
      raise exception 'that square is taken' using errcode = 'P0001', hint = 'move';
    end if;
    v_mark := p_state->'marks'->>p_seat::text;
    v_board := overlay(v_board placing v_mark from v_cell + 1 for 1);
    v_state := p_state || jsonb_build_object('board', v_board, 'last', v_cell);
    v_line := games_ttt_line(v_board, v_n, v_mark);
    if v_line is not null then
      return jsonb_build_object('state', v_state || jsonb_build_object('line', to_jsonb(v_line)),
                                'result', p_seat);
    end if;
    return jsonb_build_object('state', v_state,
                              'result', case when position('.' in v_board) = 0 then 0 end);
  end if;
  if p_game = 'dots' then
    v_n := (p_state->>'n')::integer;
    v_lines := p_state->>'lines';
    v_boxes := p_state->>'boxes';
    v_edge := case when jsonb_typeof(p_move->'edge') = 'number' then (p_move->>'edge')::integer end;
    if v_edge is null or v_edge < 0 or v_edge >= length(v_lines) then
      raise exception 'bad move' using errcode = 'P0001', hint = 'move';
    end if;
    if substr(v_lines, v_edge + 1, 1) <> '.' then
      raise exception 'that line is drawn' using errcode = 'P0001', hint = 'move';
    end if;
    v_lines := overlay(v_lines placing p_seat::text from v_edge + 1 for 1);
    foreach b in array games_dots_boxes(v_n, v_edge) loop
      if games_dots_drawn(v_lines, v_n, b) = 4 then
        v_boxes := overlay(v_boxes placing p_seat::text from b + 1 for 1);
        v_got := v_got + 1;
      end if;
    end loop;
    return jsonb_build_object(
      'state', p_state || jsonb_build_object('lines', v_lines, 'boxes', v_boxes, 'last', v_edge),
      'result', null, 'again', v_got > 0, 'done', position('.' in v_boxes) = 0);
  end if;
  if p_game = 'guess' then
    v_lo := (p_state->>'lo')::integer;
    v_hi := (p_state->>'hi')::integer;
    v_secret := (p_state->>'secret')::integer;
    v_g := case when jsonb_typeof(p_move->'guess') = 'number' then (p_move->>'guess')::integer end;
    if v_g is null or v_g < v_lo or v_g > v_hi then
      raise exception 'guess a number from % to %', v_lo, v_hi using errcode = 'P0001', hint = 'move';
    end if;
    v_r := case when v_g = v_secret then 'hit' when v_g < v_secret then 'up' else 'down' end;
    v_state := p_state || jsonb_build_object(
      'log', (p_state->'log') || jsonb_build_array(jsonb_build_object('s', p_seat, 'g', v_g, 'r', v_r)));
    if v_r = 'up' then
      return jsonb_build_object('state', v_state || jsonb_build_object('lo', v_g + 1), 'result', null);
    end if;
    if v_r = 'down' then
      return jsonb_build_object('state', v_state || jsonb_build_object('hi', v_g - 1), 'result', null);
    end if;
    v_wins := coalesce((p_state->'wins'->>p_seat::text)::integer, 0) + 1;
    v_state := v_state || jsonb_build_object(
      'wins', (p_state->'wins') || jsonb_build_object(p_seat::text, v_wins),
      'reveal', jsonb_build_object('round', p_state->'round', 'secret', v_secret, 'seat', p_seat,
                                   'log', v_state->'log'));
    if v_wins >= (p_state->>'need')::integer then
      return jsonb_build_object('state', v_state, 'result', p_seat);
    end if;
    return jsonb_build_object(
      'state', v_state || jsonb_build_object('lo', 1, 'hi', 100, 'log', '[]'::jsonb,
                                             'secret', 1 + floor(random() * 100)::integer,
                                             'round', (p_state->>'round')::integer + 1),
      'result', null, 'newround', true);
  end if;
  raise exception 'game % has no moves on the server', p_game using errcode = 'P0001', hint = 'match';
end $$;

-- Server computer player for Guess the Number (the game's "medium"): the
-- middle of the open range, give or take a quarter of it. It never sees the
-- secret.
create function public.games_guess_bot(p_state jsonb) returns integer
language plpgsql volatile set search_path = public as $$
declare
  v_lo integer := (p_state->>'lo')::integer;
  v_hi integer := (p_state->>'hi')::integer;
  v_q integer := (v_hi - v_lo) / 4;
begin
  return least(v_hi, greatest(v_lo, (v_lo + v_hi) / 2 + floor(random() * (2 * v_q + 1))::integer - v_q));
end $$;

create or replace function public.games_bot(p_game text, p_state jsonb, p_seat smallint, p_others text[]) returns jsonb
language plpgsql volatile set search_path = public as $$
begin
  if p_game = 'tictactoe' then
    return jsonb_build_object('cell', games_ttt_bot(p_state->>'board', (p_state->>'n')::integer,
                                                     p_state->'marks'->>p_seat::text, p_others));
  end if;
  if p_game = 'dots' then
    return jsonb_build_object('edge', games_dots_bot(p_state));
  end if;
  if p_game = 'guess' then
    return jsonb_build_object('guess', games_guess_bot(p_state));
  end if;
  raise exception 'no computer player for %', p_game;
end $$;

-- After a move: end the match, give the mover another turn, start a new
-- round with the next starter, or pass the turn on.
create or replace function public.games_after_move(p_match uuid, p_seat smallint, p_out jsonb, p_at timestamptz)
returns void
language plpgsql security definer set search_path = public as $$
declare
  m       matches%rowtype;
  v_win   smallint;
  v_top   integer;
  v_ties  integer;
  v_next  smallint;
begin
  if p_out->>'result' is not null then
    perform games_finish(p_match, (p_out->>'result')::smallint, 'normal');
    return;
  end if;
  select * into m from matches where id = p_match;
  if coalesce((p_out->>'done')::boolean, false) then
    -- most boxes among the players still in wins; a tie for most is a draw
    with c as (
      select seat, length(m.state->>'boxes') - length(replace(m.state->>'boxes', seat::text, '')) as boxes
        from match_seats where match_id = p_match and out is null)
    select max(boxes), count(*) filter (where boxes = (select max(boxes) from c)),
           min(seat) filter (where boxes = (select max(boxes) from c))
      into v_top, v_ties, v_win
      from c;
    perform games_finish(p_match, case when v_ties = 1 then v_win else 0::smallint end, 'normal');
    return;
  end if;
  if coalesce((p_out->>'newround')::boolean, false) then
    v_next := games_next_seat(p_match, (m.state->>'starter')::smallint);
    update matches set state = state || jsonb_build_object('starter', v_next) where id = p_match;
  elsif coalesce((p_out->>'again')::boolean, false)
        and exists (select 1 from match_seats where match_id = p_match and seat = p_seat and out is null) then
    v_next := p_seat;
  else
    v_next := games_next_seat(p_match, p_seat);
  end if;
  update matches set turn = v_next, turn_started = p_at,
                     turn_deadline = p_at + make_interval(secs => games_turn_seconds(m.game)),
                     version = version + 1, updated_at = now()
   where id = p_match;
end $$;

-- Brings a match up to date: computer players move (0.8 s after their turn
-- starts) and players whose clock ran out are knocked out. Snake has no
-- turns: a person who has not polled for 15 s is knocked out instead.
create or replace function public.games_advance(p_match uuid) returns void
language plpgsql security definer set search_path = public as $$
declare
  m        matches%rowtype;
  v_bot    boolean;
  v_others text[];
  v_out    jsonb;
  v_due    timestamptz;
  v_at     timestamptz;
  v_seat   smallint;
  step     integer;
begin
  for step in 1 .. 200 loop
    select * into m from matches where id = p_match for update;
    exit when m.status is distinct from 'playing';
    if m.game = 'snake' then
      for v_seat in select seat from match_seats
                     where match_id = p_match and not bot and out is null
                       and last_seen < now() - interval '15 seconds' order by seat loop
        perform games_knock_out(p_match, v_seat, 'timeout', now());
      end loop;
      exit;
    end if;
    select bot into v_bot from match_seats where match_id = p_match and seat = m.turn;
    if v_bot then
      v_due := m.turn_started + interval '0.8 seconds';
      exit when now() < v_due;
      v_at := case when now() - v_due < interval '5 seconds' then now() else v_due end;
      select array_agg(m.state->'marks'->>seat::text order by (seat - m.turn + m.seats) % m.seats)
        into v_others
        from match_seats where match_id = p_match and out is null and seat <> m.turn;
      v_out := games_apply(m.game, m.state, m.turn, games_bot(m.game, m.state, m.turn, v_others));
      update matches set state = v_out->'state', version = version + 1, updated_at = now() where id = p_match;
      perform games_after_move(p_match, m.turn, v_out, v_at);
    elsif m.turn_deadline < now() then
      perform games_knock_out(p_match, m.turn, 'timeout', m.turn_deadline);
    else
      exit;
    end if;
  end loop;
end $$;

-- The person whose device runs a Snake match: the first person still in.
create function public.games_host(p_match uuid) returns uuid
language sql stable security definer set search_path = public as $$
  select player_id from match_seats
   where match_id = p_match and not bot and out is null order by joined_at limit 1
$$;

-- What one player may see of a match. The Guess the Number secret is left out.
create or replace function public.games_view(p_match uuid, p_player uuid) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  m       matches%rowtype;
  v_seat  smallint;
begin
  select * into m from matches where id = p_match;
  if m.id is null then
    raise exception 'match not found' using errcode = 'P0001', hint = 'match';
  end if;
  select seat into v_seat from match_seats where match_id = p_match and player_id = p_player;
  if v_seat is null then
    raise exception 'not your match' using errcode = 'P0001', hint = 'match';
  end if;
  return jsonb_build_object(
    'id', m.id, 'game', m.game, 'kind', m.kind, 'code', m.code, 'seats', m.seats,
    'status', m.status, 'you', v_seat, 'turn', m.turn, 'state', m.state - 'secret', 'version', m.version,
    'winner', m.winner, 'end_reason', m.end_reason,
    'ms_left', case when m.turn_deadline is null then null
                    else greatest(0, floor(extract(epoch from (m.turn_deadline - now())) * 1000))::bigint end,
    'waited_ms', floor(extract(epoch from (now() - m.created_at)) * 1000)::bigint,
    'host', games_host(p_match) = p_player,
    'players', (select jsonb_agg(jsonb_build_object(
                   'seat', s.seat, 'username', p.username,
                   'rating', case when s.bot then null else coalesce(g.rating, 1000) end,
                   'bot', s.bot, 'out', s.out, 'delta', s.delta, 'rematch', s.rematch,
                   'mark', m.state->'marks'->>s.seat::text) order by s.seat)
                  from match_seats s
                  left join players p on p.id = s.player_id
                  left join game_stats g on g.player_id = s.player_id and g.game = m.game
                 where s.match_id = m.id),
    'rating', coalesce((select rating from game_stats where player_id = p_player and game = m.game), 1000),
    'next_match', m.next_match);
end $$;

-- The host's device reports how a Snake match ended: the winning seat, or 0
-- for a draw.
create function public.games_snake_end(p_token text, p_match uuid, p_winner integer) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me uuid := games_player(p_token);
  m    matches%rowtype;
begin
  select * into m from matches where id = p_match for update;
  if m.id is null or m.game <> 'snake' then
    raise exception 'not a snake match' using errcode = 'P0001', hint = 'match';
  end if;
  if m.status = 'playing' then
    if games_host(p_match) is distinct from v_me then
      raise exception 'only the host reports the result' using errcode = 'P0001', hint = 'move';
    end if;
    if p_winner is null or p_winner < 0 or p_winner > m.seats then
      raise exception 'bad result' using errcode = 'P0001', hint = 'move';
    end if;
    perform games_finish(p_match, p_winner::smallint, 'normal');
  end if;
  return games_view(p_match, v_me);
end $$;

-- Only the 15 client functions stay callable; every helper is private.
do $$
declare f record;
begin
  for f in select p.oid::regprocedure as sig from pg_proc p
            where p.pronamespace = 'public'::regnamespace and p.proname like 'games\_%'
  loop
    execute format('revoke execute on function %s from public, anon, authenticated', f.sig);
  end loop;
end $$;
grant execute on function
  public.games_signup(text, text),
  public.games_login(text, text),
  public.games_logout(text),
  public.games_profile(text),
  public.games_me(text),
  public.games_leaderboard(text, integer),
  public.games_quick_match(text, text, integer),
  public.games_create_room(text, text, integer),
  public.games_join_room(text, text, text),
  public.games_start_now(text, uuid),
  public.games_poll(text, uuid),
  public.games_move(text, uuid, jsonb),
  public.games_leave(text, uuid),
  public.games_rematch(text, uuid),
  public.games_snake_end(text, uuid, integer)
to anon, authenticated;
