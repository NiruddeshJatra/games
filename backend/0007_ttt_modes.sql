-- 0007: Tic Tac Toe modes, series and the 10 second clock.
--
-- A Tic Tac Toe match is now a series: first to 3 round wins (draws count for
-- nothing; after 7 rounds most wins takes it, a tie is a draw). Each match has
-- a mode: classic, misere (with 3-4 players a line is two touching marks:
-- three in a row is too easy to avoid with that many colours), gravity,
-- vanishing, ultimate (2 players) or mixed
-- (every round a different mode, in a random order). The rules match
-- tic-tac-toe/tictactoe/modes.py and school.py; keep them in step.
--
-- The clock is 10 s a move (15 in ultimate) plus 2 s of grace for slow
-- phones. Running out skips the turn; 3 skips in a row and you are out.
-- Dots & Boxes and Guess the Number are unchanged.
--
-- Tic Tac Toe state: marks, mode, schedule (modes in round order), round,
-- need, maxr, wins {seat: n}, starter, miss {seat: skips in a row}, prev (the
-- last finished round: round, mode, n, board, won, line, winner) and the
-- round itself: rmode, n, k, gravity, misere, vanish, cap, board, won (ultimate:
-- 9 chars, '.' open, '=' drawn), forced, order {seat: [cells, oldest first]},
-- moves, inround (seats still in this round), outlines (misere lines of
-- players out of the round), last.

alter table public.matches add column if not exists mode text;
alter table public.matches drop constraint if exists matches_mode_check;
alter table public.matches add constraint matches_mode_check check (
  mode is null or (game = 'tictactoe'
                   and mode in ('mixed', 'classic', 'misere', 'gravity', 'vanishing', 'ultimate')
                   and (mode <> 'ultimate' or seats = 2)));

-- Matches open while this runs were made before modes: they become classic
-- series, and a match in play keeps its board as round 1.
update public.matches set mode = 'classic'
 where game = 'tictactoe' and mode is null and status in ('waiting', 'playing');
update public.matches m set state = m.state || jsonb_build_object(
    'mode', 'classic', 'rmode', 'classic', 'schedule', '["classic"]'::jsonb, 'round', 1, 'need', 3,
    'maxr', 7, 'starter', 1, 'miss', '{}'::jsonb, 'prev', null, 'k', 3, 'gravity', false,
    'misere', false, 'vanish', 0, 'cap', 0, 'won', null, 'forced', null, 'order', '{}'::jsonb,
    'outlines', '[]'::jsonb,
    'moves', length(replace(m.state->>'board', '.', '')),
    'wins', (select jsonb_object_agg(s.seat::text, 0) from public.match_seats s where s.match_id = m.id),
    'inround', (select coalesce(jsonb_agg(s.seat order by s.seat), '[]'::jsonb)
                  from public.match_seats s where s.match_id = m.id and s.out is null))
 where m.game = 'tictactoe' and m.status = 'playing' and not (m.state ? 'rmode');

-- ── Rules ───────────────────────────────────────────────────────────────────

create function public.games_ttt_modes(p_seats integer) returns text[]
language sql immutable set search_path = public as $$
  select case when p_seats = 2 then array['classic','misere','gravity','vanishing','ultimate']
              else array['classic','misere','gravity','vanishing'] end
$$;

-- The k cells of a line of `p_mark` on an n x n board, or null.
create function public.games_ttt_line_k(p_board text, p_n integer, p_k integer, p_mark text) returns integer[]
language plpgsql immutable set search_path = public as $$
declare
  i integer; d integer; j integer; r integer; c integer; dr integer; dc integer; v_cells integer[];
begin
  for i in 0 .. p_n * p_n - 1 loop
    continue when substr(p_board, i + 1, 1) <> p_mark;
    r := i / p_n; c := i % p_n;
    for d in 1 .. 4 loop
      dr := (array[0, 1, 1, 1])[d]; dc := (array[1, 0, 1, -1])[d];
      continue when r + (p_k - 1) * dr > p_n - 1 or c + (p_k - 1) * dc not between 0 and p_n - 1;
      v_cells := array[i];
      for j in 1 .. p_k - 1 loop
        exit when substr(p_board, (r + j * dr) * p_n + c + j * dc + 1, 1) <> p_mark;
        v_cells := v_cells || ((r + j * dr) * p_n + c + j * dc);
      end loop;
      if array_length(v_cells, 1) = p_k then
        return v_cells;
      end if;
    end loop;
  end loop;
  return null;
end $$;

-- A fresh round of a mode for these seats.
create function public.games_ttt_round(p_mode text, p_seats integer, p_inround integer[]) returns jsonb
language plpgsql immutable set search_path = public as $$
declare
  v_n integer := games_board_size(p_seats);
begin
  if p_mode = 'ultimate' then
    v_n := 9;
  elsif p_mode = 'gravity' then
    v_n := v_n + 2;
  end if;
  return jsonb_build_object(
    'rmode', p_mode, 'n', v_n,
    'k', case when p_mode = 'gravity' then 4 when p_mode = 'misere' and p_seats > 2 then 2 else 3 end,
    'gravity', p_mode = 'gravity', 'misere', p_mode = 'misere',
    'vanish', case when p_mode = 'vanishing' then 3 else 0 end,
    'cap', case when p_mode = 'vanishing' then 10 * coalesce(array_length(p_inround, 1), p_seats) else 0 end,
    'board', repeat('.', v_n * v_n), 'won', case when p_mode = 'ultimate' then '.........' end,
    'forced', null, 'order', '{}'::jsonb, 'moves', 0, 'inround', to_jsonb(p_inround),
    'outlines', '[]'::jsonb, 'last', null);
end $$;

create function public.games_ttt_initial(p_mode text, p_seats integer) returns jsonb
language plpgsql volatile set search_path = public as $$
declare
  v_marks jsonb := '{}'::jsonb; v_wins jsonb := '{}'::jsonb; v_sched text[]; k integer; v_all integer[];
begin
  for k in 1 .. p_seats loop
    v_marks := v_marks || jsonb_build_object(k::text, (array['X','O','T','S'])[k]);
    v_wins := v_wins || jsonb_build_object(k::text, 0);
  end loop;
  if p_mode = 'mixed' then
    select array_agg(x order by random()) into v_sched from unnest(games_ttt_modes(p_seats)) x;
  else
    v_sched := array[p_mode];
  end if;
  v_all := array(select generate_series(1, p_seats));
  return jsonb_build_object('marks', v_marks, 'mode', p_mode, 'schedule', to_jsonb(v_sched),
                            'round', 1, 'need', 3, 'maxr', 7, 'wins', v_wins, 'starter', 1,
                            'miss', '{}'::jsonb, 'prev', null)
         || games_ttt_round(v_sched[1], p_seats, v_all);
end $$;

-- Seconds a Tic Tac Toe move may take, grace included; other games as before.
create function public.games_clock(p_game text, p_state jsonb) returns integer
language sql immutable set search_path = public as $$
  select case when p_game = 'tictactoe'
              then case when p_state->>'rmode' = 'ultimate' then 15 else 10 end + 2
              else games_turn_seconds(p_game) end
$$;

-- The next seat still in the round after `p_after`, going round the table.
create function public.games_ttt_next(p_state jsonb, p_after smallint) returns smallint
language sql immutable set search_path = public as $$
  select s::smallint from jsonb_array_elements_text(p_state->'inround') x(s)
   order by (s::integer <= p_after), s::integer limit 1
$$;

-- Squares the player to move may take.
create function public.games_ttt_legal(p_state jsonb) returns integer[]
language plpgsql immutable set search_path = public as $$
declare
  v_n integer := (p_state->>'n')::integer; v_board text := p_state->>'board';
  v_won text := p_state->>'won'; v_forced integer := (p_state->>'forced')::integer;
  v_out integer[] := '{}'; i integer; b integer; r integer;
begin
  if p_state->>'rmode' = 'ultimate' then
    for i in 0 .. 80 loop
      b := i / 27 * 3 + i % 9 / 3;
      if substr(v_board, i + 1, 1) = '.' and substr(v_won, b + 1, 1) = '.'
         and (v_forced is null or substr(v_won, v_forced + 1, 1) <> '.' or b = v_forced) then
        v_out := v_out || i;
      end if;
    end loop;
  elsif (p_state->>'gravity')::boolean then
    for i in 0 .. v_n - 1 loop
      r := v_n - 1;
      while r >= 0 and substr(v_board, r * v_n + i + 1, 1) <> '.' loop
        r := r - 1;
      end loop;
      if r >= 0 then v_out := v_out || (r * v_n + i); end if;
    end loop;
  else
    for i in 0 .. v_n * v_n - 1 loop
      if substr(v_board, i + 1, 1) = '.' then v_out := v_out || i; end if;
    end loop;
  end if;
  return v_out;
end $$;

-- One Tic Tac Toe move. Returns {state, roundwin}: roundwin is the seat that
-- won the round, 0 for a drawn round, absent while it goes on.
create function public.games_ttt_apply(p_state jsonb, p_seat smallint, p_move jsonb) returns jsonb
language plpgsql volatile set search_path = public as $$
declare
  v_n integer := (p_state->>'n')::integer;
  v_board text := p_state->>'board';
  v_mark text := p_state->'marks'->>p_seat::text;
  v_cell integer; v_state jsonb; v_line integer[]; v_won text; v_small text; b integer; k integer;
  v_order jsonb; v_moves integer; v_in jsonb; v_other smallint;
begin
  v_cell := case when jsonb_typeof(p_move->'cell') = 'number' then (p_move->>'cell')::integer end;
  if v_cell is null or v_cell < 0 or v_cell >= v_n * v_n then
    raise exception 'bad move' using errcode = 'P0001', hint = 'move';
  end if;
  if substr(v_board, v_cell + 1, 1) <> '.' then
    raise exception 'that square is taken' using errcode = 'P0001', hint = 'move';
  end if;
  if not v_cell = any (games_ttt_legal(p_state)) then
    raise exception 'you cannot play there' using errcode = 'P0001', hint = 'move';
  end if;
  v_board := overlay(v_board placing v_mark from v_cell + 1 for 1);
  v_moves := coalesce((p_state->>'moves')::integer, 0) + 1;
  v_state := p_state || jsonb_build_object('last', v_cell, 'moves', v_moves,
                                           'miss', coalesce(p_state->'miss', '{}'::jsonb) || jsonb_build_object(p_seat::text, 0));

  if p_state->>'rmode' = 'ultimate' then
    v_won := p_state->>'won';
    b := v_cell / 27 * 3 + v_cell % 9 / 3;
    v_small := '';
    for k in 0 .. 8 loop
      v_small := v_small || substr(v_board, b / 3 * 27 + k / 3 * 9 + b % 3 * 3 + k % 3 + 1, 1);
    end loop;
    if games_ttt_line_k(v_small, 3, 3, v_mark) is not null then
      v_won := overlay(v_won placing v_mark from b + 1 for 1);
    elsif position('.' in v_small) = 0 then
      v_won := overlay(v_won placing '=' from b + 1 for 1);
    end if;
    v_state := v_state || jsonb_build_object('board', v_board, 'won', v_won,
                                             'forced', v_cell / 9 % 3 * 3 + v_cell % 3);
    v_line := games_ttt_line_k(v_won, 3, 3, v_mark);
    if v_line is not null then
      return jsonb_build_object('state', v_state || jsonb_build_object('line', to_jsonb(v_line)), 'roundwin', p_seat);
    end if;
    if position('.' in v_won) = 0 then
      return jsonb_build_object('state', v_state, 'roundwin', 0);
    end if;
    return jsonb_build_object('state', v_state);
  end if;

  if (p_state->>'vanish')::integer > 0 then
    v_order := coalesce(p_state->'order'->p_seat::text, '[]'::jsonb) || to_jsonb(v_cell);
    if jsonb_array_length(v_order) > (p_state->>'vanish')::integer then
      v_board := overlay(v_board placing '.' from (v_order->>0)::integer + 1 for 1);
      v_order := v_order - 0;
    end if;
    v_state := v_state || jsonb_build_object('order', (p_state->'order') || jsonb_build_object(p_seat::text, v_order));
  end if;
  v_state := v_state || jsonb_build_object('board', v_board);
  v_line := games_ttt_line_k(v_board, v_n, (p_state->>'k')::integer, v_mark);
  if v_line is not null and not (p_state->>'misere')::boolean then
    return jsonb_build_object('state', v_state || jsonb_build_object('line', to_jsonb(v_line)), 'roundwin', p_seat);
  end if;
  if v_line is not null then
    -- misere: the line-maker is out of the round; the last one in wins it
    v_in := (select coalesce(jsonb_agg(x), '[]'::jsonb) from jsonb_array_elements(p_state->'inround') x
              where x::text::integer <> p_seat);
    v_state := v_state || jsonb_build_object('inround', v_in,
                                             'outlines', (p_state->'outlines') || jsonb_build_array(to_jsonb(v_line)));
    if jsonb_array_length(v_in) = 1 then
      v_other := (v_in->>0)::smallint;
      return jsonb_build_object('state', v_state || jsonb_build_object('line', to_jsonb(v_line)), 'roundwin', v_other);
    end if;
    if position('.' in v_board) = 0 then                 -- the board filled up: a drawn round
      return jsonb_build_object('state', v_state, 'roundwin', 0);
    end if;
    return jsonb_build_object('state', v_state);
  end if;
  if position('.' in v_board) = 0
     or ((p_state->>'vanish')::integer > 0 and v_moves >= (p_state->>'cap')::integer) then
    return jsonb_build_object('state', v_state, 'roundwin', 0);
  end if;
  return jsonb_build_object('state', v_state);
end $$;

-- The computer: take a round win, block the next player's (not in misere or
-- ultimate), in misere avoid making a line, in ultimate grab a small board;
-- otherwise the old heuristic on plain boards, or any legal square.
create function public.games_ttt_bot2(p_state jsonb, p_seat smallint) returns integer
language plpgsql volatile set search_path = public as $$
declare
  v_legal integer[] := games_ttt_legal(p_state); c integer; v_out jsonb; o text; v_safe integer[] := '{}';
  v_others text[]; v_misere boolean := (p_state->>'misere')::boolean; v_ult boolean := p_state->>'rmode' = 'ultimate';
begin
  foreach c in array v_legal loop
    v_out := games_ttt_apply(p_state, p_seat, jsonb_build_object('cell', c));
    if (v_out->>'roundwin')::integer = p_seat and not v_misere then return c; end if;
    if v_misere and v_out->'state'->'inround' @> to_jsonb(p_seat) and v_out->>'roundwin' is null then
      v_safe := v_safe || c;
    end if;
    if v_ult and substr(v_out->'state'->>'won', c / 27 * 3 + c % 9 / 3 + 1, 1) = p_state->'marks'->>p_seat::text then
      return c;
    end if;
  end loop;
  if v_misere then
    return coalesce(v_safe[1 + floor(random() * array_length(v_safe, 1))::integer],
                    v_legal[1 + floor(random() * array_length(v_legal, 1))::integer]);
  end if;
  if not v_ult then
    select array_agg(s order by (s::integer <= p_seat), s::integer) into v_others
      from jsonb_array_elements_text(p_state->'inround') x(s) where s::integer <> p_seat;
    foreach o in array coalesce(v_others, '{}') loop
      foreach c in array v_legal loop
        v_out := games_ttt_apply(p_state, o::smallint, jsonb_build_object('cell', c));
        if (v_out->>'roundwin')::integer = o::integer then return c; end if;
      end loop;
    end loop;
  end if;
  if p_state->>'rmode' = 'classic' then
    select array_agg(p_state->'marks'->>s order by (s::integer <= p_seat), s::integer) into v_others
      from jsonb_array_elements_text(p_state->'inround') x(s) where s::integer <> p_seat;
    return games_ttt_bot(p_state->>'board', (p_state->>'n')::integer, p_state->'marks'->>p_seat::text, v_others);
  end if;
  return v_legal[1 + floor(random() * array_length(v_legal, 1))::integer];
end $$;

-- ── Rounds and the clock ────────────────────────────────────────────────────

-- A round is over: count it, then end the match or start the next round
-- (with 4 s for the screens to show the result).
create function public.games_ttt_end_round(p_match uuid, p_winner smallint, p_at timestamptz) returns void
language plpgsql security definer set search_path = public as $$
declare
  m matches%rowtype; st jsonb; v_wins jsonb; v_top integer; v_ties integer; v_best smallint;
  v_round integer; v_sched jsonb; v_starter smallint; v_in integer[]; v_start timestamptz;
begin
  select * into m from matches where id = p_match for update;
  if m.status <> 'playing' then return; end if;
  st := m.state;
  v_wins := st->'wins';
  if p_winner > 0 then
    v_wins := v_wins || jsonb_build_object(p_winner::text, (v_wins->>p_winner::text)::integer + 1);
  end if;
  v_round := (st->>'round')::integer;
  st := st || jsonb_build_object('wins', v_wins, 'prev', jsonb_build_object(
          'round', v_round, 'mode', st->'rmode', 'n', st->'n', 'board', st->'board', 'won', st->'won',
          'line', case when p_winner > 0 then st->'line' end, 'winner', p_winner));
  update matches set state = st where id = p_match;
  if p_winner > 0 and (v_wins->>p_winner::text)::integer >= (st->>'need')::integer then
    perform games_finish(p_match, p_winner, 'normal');
    return;
  end if;
  if v_round >= (st->>'maxr')::integer then
    with w as (select s.seat, (v_wins->>s.seat::text)::integer as n
                 from match_seats s where s.match_id = p_match and s.out is null)
    select max(n), count(*) filter (where n = (select max(n) from w)), min(seat) filter (where n = (select max(n) from w))
      into v_top, v_ties, v_best from w;
    perform games_finish(p_match, case when v_ties = 1 then v_best else 0::smallint end, 'normal');
    return;
  end if;
  v_starter := games_next_seat(p_match, (st->>'starter')::smallint);
  v_in := array(select seat from match_seats where match_id = p_match and out is null order by seat);
  v_sched := st->'schedule';
  st := st || jsonb_build_object('round', v_round + 1, 'starter', v_starter, 'line', null)
            || games_ttt_round(v_sched->>(v_round % jsonb_array_length(v_sched)), m.seats, v_in);
  v_start := p_at + interval '4 seconds';
  update matches set state = st, turn = v_starter, turn_started = v_start,
                     turn_deadline = v_start + make_interval(secs => games_clock(m.game, st)),
                     version = version + 1, updated_at = now()
   where id = p_match;
end $$;

-- The clock ran out: skip the turn, or knock out a player on their third skip in a row.
create function public.games_ttt_skip(p_match uuid, p_seat smallint, p_at timestamptz) returns void
language plpgsql security definer set search_path = public as $$
declare
  m matches%rowtype; st jsonb; v_miss integer;
begin
  select * into m from matches where id = p_match for update;
  v_miss := coalesce((m.state->'miss'->>p_seat::text)::integer, 0) + 1;
  if v_miss >= 3 then
    perform games_knock_out(p_match, p_seat, 'timeout', p_at);
    return;
  end if;
  st := m.state || jsonb_build_object('forced', null,
                                      'miss', coalesce(m.state->'miss', '{}'::jsonb) || jsonb_build_object(p_seat::text, v_miss));
  update matches set state = st, turn = games_ttt_next(st, p_seat), turn_started = p_at,
                     turn_deadline = p_at + make_interval(secs => games_clock(m.game, st)),
                     version = version + 1, updated_at = now()
   where id = p_match;
end $$;

-- ── The shared match functions, now knowing about Tic Tac Toe rounds ───────

create or replace function public.games_apply(p_game text, p_state jsonb, p_seat smallint, p_move jsonb) returns jsonb
language plpgsql volatile set search_path = public as $$
declare
  v_n integer; v_lines text; v_boxes text; v_edge integer; b integer; v_got integer := 0;
  v_g integer; v_lo integer; v_hi integer; v_secret integer; v_wins integer; v_r text; v_state jsonb;
begin
  if p_game = 'tictactoe' then
    return games_ttt_apply(p_state, p_seat, p_move);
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

create or replace function public.games_bot(p_game text, p_state jsonb, p_seat smallint, p_others text[]) returns jsonb
language plpgsql volatile set search_path = public as $$
begin
  if p_game = 'tictactoe' then
    return jsonb_build_object('cell', games_ttt_bot2(p_state, p_seat));
  end if;
  if p_game = 'dots' then
    return jsonb_build_object('edge', games_dots_bot(p_state));
  end if;
  if p_game = 'guess' then
    return jsonb_build_object('guess', games_guess_bot(p_state));
  end if;
  raise exception 'no computer player for %', p_game;
end $$;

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
  select * into m from matches where id = p_match;
  if m.game = 'tictactoe' then
    if p_out->>'roundwin' is not null then
      perform games_ttt_end_round(p_match, (p_out->>'roundwin')::smallint, p_at);
      return;
    end if;
    update matches set turn = games_ttt_next(m.state, p_seat), turn_started = p_at,
                       turn_deadline = p_at + make_interval(secs => games_clock(m.game, m.state)),
                       version = version + 1, updated_at = now()
     where id = p_match;
    return;
  end if;
  if p_out->>'result' is not null then
    perform games_finish(p_match, (p_out->>'result')::smallint, 'normal');
    return;
  end if;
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
      if m.game = 'tictactoe' then
        perform games_ttt_skip(p_match, m.turn, m.turn_deadline);
      else
        perform games_knock_out(p_match, m.turn, 'timeout', m.turn_deadline);
      end if;
    else
      exit;
    end if;
  end loop;
end $$;

create or replace function public.games_knock_out(p_match uuid, p_seat smallint, p_reason text, p_at timestamptz)
returns void
language plpgsql security definer set search_path = public as $$
declare
  m        matches%rowtype;
  v_left   integer;
  v_people integer;
  v_last   smallint;
  st       jsonb;
begin
  select * into m from matches where id = p_match for update;
  if m.status <> 'playing' then return; end if;
  update match_seats set out = p_reason where match_id = p_match and seat = p_seat and out is null;
  select count(*), count(*) filter (where not bot), min(seat)
    into v_left, v_people, v_last
    from match_seats where match_id = p_match and out is null;
  if v_left <= 1 then
    perform games_finish(p_match, coalesce(v_last, 0::smallint), p_reason);
  elsif v_people = 0 then
    perform games_finish(p_match, 0::smallint, 'abandoned');
  elsif m.game = 'tictactoe' then
    st := m.state || jsonb_build_object('inround',
            (select coalesce(jsonb_agg(x), '[]'::jsonb) from jsonb_array_elements(m.state->'inround') x
              where x::text::integer <> p_seat));
    update matches set state = st where id = p_match;
    if jsonb_array_length(st->'inround') <= 1 then
      perform games_ttt_end_round(p_match, coalesce((st->'inround'->>0)::smallint, 0::smallint), p_at);
    elsif m.turn = p_seat then
      update matches set turn = games_ttt_next(st, p_seat), turn_started = p_at,
                         turn_deadline = p_at + make_interval(secs => games_clock(m.game, st)),
                         version = version + 1, updated_at = now()
       where id = p_match;
    else
      update matches set version = version + 1, updated_at = now() where id = p_match;
    end if;
  elsif m.turn = p_seat then
    update matches set turn = games_next_seat(p_match, p_seat), turn_started = p_at,
                       turn_deadline = p_at + make_interval(secs => games_turn_seconds(m.game)),
                       version = version + 1, updated_at = now()
     where id = p_match;
  else
    update matches set version = version + 1, updated_at = now() where id = p_match;
  end if;
end $$;

create or replace function public.games_start(p_match uuid) returns void
language plpgsql security definer set search_path = public as $$
declare
  m matches%rowtype; st jsonb; v_start timestamptz := now();
begin
  select * into m from matches where id = p_match for update;
  update match_seats set seat = seat + 10 where match_id = p_match;
  with o as (select seat, row_number() over (order by random()) as k
               from match_seats where match_id = p_match)
  update match_seats s set seat = o.k from o where s.match_id = p_match and s.seat = o.seat;
  if m.game = 'tictactoe' then
    st := games_ttt_initial(coalesce(m.mode, 'classic'), m.seats);
    v_start := now() + interval '3 seconds';         -- the board is still being drawn
  else
    st := games_initial_state(m.game, m.seats);
  end if;
  update matches set
      status = 'playing', code = null, state = st,
      turn = 1, turn_started = v_start,
      turn_deadline = v_start + make_interval(secs => games_clock(m.game, st)),
      version = version + 1, updated_at = now()
   where id = p_match;
end $$;

-- ── Client API: quick match and invites take a mode ─────────────────────────

create function public.games_check_mode(p_game text, p_mode text, p_seats integer) returns text
language plpgsql immutable set search_path = public as $$
begin
  if p_game <> 'tictactoe' then
    return null;
  end if;
  if p_mode = 'mixed' or p_mode = any (games_ttt_modes(p_seats)) then
    return p_mode;
  end if;
  raise exception 'that mode is not open for % players', p_seats using errcode = 'P0001', hint = 'match';
end $$;

drop function if exists public.games_quick_match(text, text, integer);
create function public.games_quick_match(p_token text, p_game text, p_seats integer default 2,
                                         p_mode text default 'classic') returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me    uuid := games_player(p_token);
  v_match uuid;
  v_mode  text;
begin
  perform games_initial_state(p_game, 2);    -- rejects games that are not online yet
  if p_seats is null or p_seats not between 2 and 4 then
    raise exception 'pick 2, 3 or 4 players' using errcode = 'P0001', hint = 'match';
  end if;
  v_mode := games_check_mode(p_game, p_mode, p_seats);
  perform games_tidy();
  select m.id into v_match from matches m join match_seats s on s.match_id = m.id
   where m.status = 'waiting' and m.kind = 'quick' and m.game = p_game and m.seats = p_seats
     and m.mode is not distinct from v_mode and s.player_id = v_me
   limit 1;
  perform games_leave_waiting(v_me, p_game, v_match);
  if v_match is not null then
    update match_seats set last_seen = now() where match_id = v_match and player_id = v_me;
    return games_view(v_match, v_me);
  end if;

  select m.id into v_match from matches m
   where m.status = 'waiting' and m.kind = 'quick' and m.game = p_game and m.seats = p_seats
     and m.mode is not distinct from v_mode
     and (select count(*) from match_seats s where s.match_id = m.id) < m.seats
   order by m.created_at
   limit 1 for update skip locked;
  if v_match is null then
    insert into matches (game, kind, seats, mode) values (p_game, 'quick', p_seats, v_mode) returning id into v_match;
  end if;
  insert into match_seats (match_id, seat, player_id) values (v_match, games_free_seat(v_match), v_me);
  update matches set version = version + 1, updated_at = now() where id = v_match;
  perform games_ensure_stats(v_me, p_game);
  if (select count(*) from match_seats where match_id = v_match) = p_seats then
    perform games_start(v_match);
  end if;
  return games_view(v_match, v_me);
end $$;

drop function if exists public.games_create_room(text, text, integer);
create function public.games_create_room(p_token text, p_game text, p_seats integer default 2,
                                         p_mode text default 'classic') returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me    uuid := games_player(p_token);
  v_code  text;
  v_match uuid;
  v_mode  text;
  i       integer;
begin
  perform games_initial_state(p_game, 2);
  if p_seats is null or p_seats not between 2 and 4 then
    raise exception 'pick 2, 3 or 4 players' using errcode = 'P0001', hint = 'match';
  end if;
  v_mode := games_check_mode(p_game, p_mode, p_seats);
  perform games_tidy();
  perform games_leave_waiting(v_me, p_game, null);
  for i in 1 .. 20 loop
    -- no I or O, so the code cannot be confused with 1 and 0
    v_code := (select string_agg(substr('ABCDEFGHJKLMNPQRSTUVWXYZ', 1 + floor(random() * 24)::int, 1), '')
                 from generate_series(1, 4));
    begin
      insert into matches (game, kind, code, seats, mode) values (p_game, 'room', v_code, p_seats, v_mode)
      returning id into v_match;
      exit;
    exception when unique_violation then
      v_match := null;
    end;
  end loop;
  if v_match is null then
    raise exception 'could not open a table, try again' using errcode = 'P0001', hint = 'room';
  end if;
  insert into match_seats (match_id, seat, player_id) values (v_match, 1, v_me);
  perform games_ensure_stats(v_me, p_game);
  return games_view(v_match, v_me);
end $$;

-- A rematch keeps the mode.
create or replace function public.games_rematch(p_token text, p_match uuid) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me    uuid := games_player(p_token);
  m       matches%rowtype;
  s       match_seats%rowtype;
  v_new   uuid;
  v_k     integer := 0;
  v_b     integer;
  r       record;
begin
  select * into m from matches where id = p_match for update;
  select * into s from match_seats where match_id = p_match and player_id = v_me;
  if m.id is null or s.seat is null then
    raise exception 'not your match' using errcode = 'P0001', hint = 'match';
  end if;
  if m.status <> 'over' then
    raise exception 'this game is still going' using errcode = 'P0001', hint = 'match';
  end if;
  if s.out = 'resign' then
    raise exception 'you left this game' using errcode = 'P0001', hint = 'match';
  end if;
  update match_seats set rematch = true where match_id = p_match and seat = s.seat;
  update matches set version = version + 1 where id = p_match;
  if m.next_match is null
     and (select count(*) from match_seats
           where match_id = p_match and not bot and out is distinct from 'resign') >= 2
     and not exists (select 1 from match_seats
                      where match_id = p_match and not bot and out is distinct from 'resign' and not rematch) then
    insert into matches (game, kind, seats, mode) values (m.game, m.kind, m.seats, m.mode) returning id into v_new;
    for r in select player_id from match_seats
              where match_id = p_match and not bot and out is distinct from 'resign' order by seat loop
      v_k := v_k + 1;
      insert into match_seats (match_id, seat, player_id) values (v_new, v_k, r.player_id);
    end loop;
    for v_b in v_k + 1 .. m.seats loop
      insert into match_seats (match_id, seat, bot) values (v_new, v_b, true);
    end loop;
    perform games_start(v_new);
    update matches set next_match = v_new, version = version + 1 where id = p_match;
  end if;
  return games_view(p_match, v_me);
end $$;

-- Only the client functions stay callable; every helper is private.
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
  public.games_quick_match(text, text, integer, text),
  public.games_create_room(text, text, integer, text),
  public.games_join_room(text, text, text),
  public.games_start_now(text, uuid),
  public.games_poll(text, uuid),
  public.games_move(text, uuid, jsonb),
  public.games_leave(text, uuid),
  public.games_rematch(text, uuid),
  public.games_snake_end(text, uuid, integer)
to anon, authenticated;
