-- 0005: Dots & Boxes online, for 2-4 players.
--
-- Board: n boxes a side (n = players + 2). Edge numbers, shared with the game:
--   horizontal edge (row r 0..n, col c 0..n-1)  = r*n + c
--   vertical edge   (row r 0..n-1, col c 0..n)  = n*(n+1) + r*(n+1) + c
--   box (r, c)                                  = r*n + c
-- `lines` and `boxes` are strings holding '.' or the seat that drew/took it.
--
-- The move result grows two flags: `again` (the mover finished a box and
-- moves again) and `done` (the board is full; the server picks the winner
-- from the players still in). Tic Tac Toe keeps {state, result}.

create or replace function public.games_initial_state(p_game text, p_seats integer) returns jsonb
language plpgsql immutable set search_path = public as $$
declare
  v_n integer; v_marks jsonb := '{}'::jsonb; k integer;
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
  raise exception 'game % is not online yet', p_game using errcode = 'P0001', hint = 'match';
end $$;

-- The four edges around a box.
create function public.games_dots_sides(p_n integer, p_box integer) returns integer[]
language sql immutable as $$
  select array[(p_box / p_n) * p_n + p_box % p_n,
               (p_box / p_n + 1) * p_n + p_box % p_n,
               p_n * (p_n + 1) + (p_box / p_n) * (p_n + 1) + p_box % p_n,
               p_n * (p_n + 1) + (p_box / p_n) * (p_n + 1) + p_box % p_n + 1]
$$;

-- The one or two boxes an edge belongs to.
create function public.games_dots_boxes(p_n integer, p_edge integer) returns integer[]
language plpgsql immutable as $$
declare r integer; c integer; v_out integer[] := '{}';
begin
  if p_edge < p_n * (p_n + 1) then
    r := p_edge / p_n; c := p_edge % p_n;
    if r > 0 then v_out := v_out || ((r - 1) * p_n + c); end if;
    if r < p_n then v_out := v_out || (r * p_n + c); end if;
  else
    r := (p_edge - p_n * (p_n + 1)) / (p_n + 1); c := (p_edge - p_n * (p_n + 1)) % (p_n + 1);
    if c > 0 then v_out := v_out || (r * p_n + c - 1); end if;
    if c < p_n then v_out := v_out || (r * p_n + c); end if;
  end if;
  return v_out;
end $$;

-- How many sides of a box are drawn.
create function public.games_dots_drawn(p_lines text, p_n integer, p_box integer) returns integer
language sql immutable as $$
  select count(*)::integer from unnest(games_dots_sides(p_n, p_box)) e
   where substr(p_lines, e + 1, 1) <> '.'
$$;

-- Applies one move. Returns {state, result, again, done}: result is the
-- winning seat or 0 for a draw (Tic Tac Toe only), null while play goes on.
create or replace function public.games_apply(p_game text, p_state jsonb, p_seat smallint, p_move jsonb) returns jsonb
language plpgsql immutable set search_path = public as $$
declare
  v_n integer; v_board text; v_cell integer; v_mark text; v_state jsonb; v_line integer[];
  v_lines text; v_boxes text; v_edge integer; b integer; v_got integer := 0;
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
  raise exception 'game % is not online yet', p_game using errcode = 'P0001', hint = 'match';
end $$;

-- Server computer player for Dots & Boxes (the game's "medium"): finish a box
-- if it can; else draw a line that gives nothing away; else the line that
-- gives the fewest boxes a third side.
create function public.games_dots_bot(p_state jsonb) returns integer
language plpgsql volatile set search_path = public as $$
declare
  v_n integer := (p_state->>'n')::integer;
  v_lines text := p_state->>'lines';
  e integer; b integer; v_cost integer; v_best integer := 99; v_pick integer[] := '{}';
begin
  for e in 0 .. length(v_lines) - 1 loop
    continue when substr(v_lines, e + 1, 1) <> '.';
    v_cost := 0;
    foreach b in array games_dots_boxes(v_n, e) loop
      if games_dots_drawn(v_lines, v_n, b) = 3 then
        return e;                                   -- finishes a box
      end if;
      if games_dots_drawn(v_lines, v_n, b) = 2 then
        v_cost := v_cost + 1;                       -- would give it a third side
      end if;
    end loop;
    if v_cost < v_best then
      v_best := v_cost; v_pick := array[e];
    elsif v_cost = v_best then
      v_pick := v_pick || e;
    end if;
  end loop;
  return v_pick[1 + floor(random() * array_length(v_pick, 1))::integer];
end $$;

-- The move a computer player makes, in each game's move format.
create function public.games_bot(p_game text, p_state jsonb, p_seat smallint, p_others text[]) returns jsonb
language plpgsql volatile set search_path = public as $$
begin
  if p_game = 'tictactoe' then
    return jsonb_build_object('cell', games_ttt_bot(p_state->>'board', (p_state->>'n')::integer,
                                                     p_state->'marks'->>p_seat::text, p_others));
  end if;
  if p_game = 'dots' then
    return jsonb_build_object('edge', games_dots_bot(p_state));
  end if;
  raise exception 'no computer player for %', p_game;
end $$;

-- After a move: end the match, give the mover another turn, or pass it on.
drop function public.games_after_move(uuid, smallint, smallint, timestamptz);
create function public.games_after_move(p_match uuid, p_seat smallint, p_out jsonb, p_at timestamptz)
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
  v_next := case when coalesce((p_out->>'again')::boolean, false)
                      and exists (select 1 from match_seats
                                   where match_id = p_match and seat = p_seat and out is null)
                 then p_seat else games_next_seat(p_match, p_seat) end;
  update matches set turn = v_next, turn_started = p_at,
                     turn_deadline = p_at + make_interval(secs => games_turn_seconds(m.game)),
                     version = version + 1, updated_at = now()
   where id = p_match;
end $$;

-- Brings a match up to date: computer players move (0.8 s after their turn
-- starts) and players whose clock ran out are knocked out. When nobody looked
-- for a while it catches up in one go, using the times things were due.
create or replace function public.games_advance(p_match uuid) returns void
language plpgsql security definer set search_path = public as $$
declare
  m        matches%rowtype;
  v_bot    boolean;
  v_others text[];
  v_out    jsonb;
  v_due    timestamptz;
  v_at     timestamptz;
  step     integer;
begin
  for step in 1 .. 200 loop
    select * into m from matches where id = p_match for update;
    exit when m.status is distinct from 'playing';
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

create or replace function public.games_move(p_token text, p_match uuid, p_move jsonb) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me    uuid := games_player(p_token);
  m       matches%rowtype;
  s       match_seats%rowtype;
  v_out   jsonb;
begin
  perform games_advance(p_match);
  select * into m from matches where id = p_match for update;
  select * into s from match_seats where match_id = p_match and player_id = v_me;
  if m.id is null or s.seat is null then
    raise exception 'not your match' using errcode = 'P0001', hint = 'match';
  end if;
  if m.status <> 'playing' then
    raise exception 'this game is over' using errcode = 'P0001', hint = 'over';
  end if;
  if s.out is not null then
    raise exception 'you are out of this game' using errcode = 'P0001', hint = 'move';
  end if;
  if m.turn <> s.seat then
    raise exception 'not your turn' using errcode = 'P0001', hint = 'move';
  end if;
  v_out := games_apply(m.game, m.state, s.seat, p_move);
  update matches set state = v_out->'state', version = version + 1, updated_at = now() where id = p_match;
  perform games_after_move(p_match, s.seat, v_out, now());
  return games_view(p_match, v_me);
end $$;

-- Only the 14 client functions stay callable; every helper is private.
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
  public.games_rematch(text, uuid)
to anon, authenticated;
