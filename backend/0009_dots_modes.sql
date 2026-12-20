-- 0009: Dots & Boxes boards, series, the 15 second clock and teams.
--
-- A Dots match now has a mode (classic, gold, shapes, inked, misere, blitz,
-- blueprints, blots, tools, mixed, teams) and a series length (best of 1, 3
-- or 5). Every round is a fresh board of the round's mode. The state:
--   mode, rmode (this round's), marks, best, need, maxr, wins {seat}, pts
--   {seat: points over the series}, round, starter, miss {seat}, schedule,
--   teams, prev (the last round, everything shown), n, lines ('.' open, seat
--   drawn, '#' cut, '~' pre-drawn), boxes ('.' open, seat taken, '#' cut,
--   'x' blotted), gold [], hl [] (highlighted), clock, misere, shape, phase
--   ('blot' while blots are picked, else 'play'), tools {seat: {eraser,
--   highlight}}, cards_done {seat: [shape]}, last,
--   secret {cards {seat: [shape]}, blots {seat: box}} (never sent; the view
--   gives each player their own part as `mine`).
-- In teams the team is (seat - 1) % 2 + 1 and the match winner is the
-- team's lowest seat (1 or 2). Team matches are not rated.

alter table public.matches add column if not exists best smallint;
alter table public.matches drop constraint if exists matches_best_check;
alter table public.matches add constraint matches_best_check check (best is null or best in (1, 3, 5));
alter table public.matches drop constraint if exists matches_mode_check;
alter table public.matches add constraint matches_mode_check check (
  mode is null
  or (game = 'tictactoe'
      and mode in ('mixed', 'classic', 'misere', 'gravity', 'vanishing', 'ultimate')
      and (mode <> 'ultimate' or seats = 2))
  or (game = 'dots'
      and mode in ('mixed', 'classic', 'gold', 'shapes', 'inked', 'misere', 'blitz', 'blueprints', 'blots',
                   'tools', 'teams')
      and (mode <> 'teams' or seats = 4)));

-- Dots matches open while this runs become classic best-of-1 matches.
update public.matches set mode = 'classic' where game = 'dots' and mode is null;
update public.matches set state = state || jsonb_build_object(
    'mode', 'classic', 'rmode', 'classic', 'best', 1, 'need', 1, 'maxr', 1, 'wins', '{}'::jsonb,
    'pts', '{}'::jsonb, 'round', 1, 'starter', 1, 'miss', '{}'::jsonb, 'schedule', '["classic"]'::jsonb,
    'teams', false, 'prev', null, 'gold', '[]'::jsonb, 'hl', '[]'::jsonb, 'clock', 15, 'misere', false,
    'phase', 'play', 'tools', '{}'::jsonb, 'cards_done', '{}'::jsonb,
    'secret', '{"cards": {}, "blots": {}}'::jsonb)
 where game = 'dots' and status = 'playing' and not (state ? 'mode');

drop function if exists public.games_dots_bot(jsonb);

-- ── Weeks and modes ─────────────────────────────────────────────────────────

-- Quick match's board of the week (UTC weeks from Monday); the client works it out the same way.
create function public.games_dots_week() returns text
language sql stable as $$
  select (array['gold', 'shapes', 'inked', 'misere', 'blitz', 'blueprints', 'blots'])
         [(((now() at time zone 'utc')::date - date '1970-01-05') / 7) % 7 + 1]
$$;

create function public.games_dots_modes(p_seats integer) returns text[]
language sql immutable as $$
  select array['mixed', 'classic', 'gold', 'shapes', 'inked', 'misere', 'blitz', 'blueprints', 'blots', 'tools']
         || case when p_seats = 4 then array['teams'] else '{}'::text[] end
$$;

create or replace function public.games_check_mode(p_game text, p_mode text, p_seats integer) returns text
language plpgsql immutable set search_path = public as $$
begin
  if p_game = 'tictactoe' then
    if p_mode = 'mixed' or p_mode = any (games_ttt_modes(p_seats)) then
      return p_mode;
    end if;
    raise exception 'that mode is not open for % players', p_seats using errcode = 'P0001', hint = 'match';
  end if;
  if p_game = 'dots' then
    if p_mode = any (games_dots_modes(p_seats)) then
      return p_mode;
    end if;
    raise exception 'that board is not open for % players', p_seats using errcode = 'P0001', hint = 'match';
  end if;
  return null;
end $$;

-- ── Boards ──────────────────────────────────────────────────────────────────

-- A k x k square of boxes with its top-left box at row r, column c.
create function public.games_dots_block(p_n integer, p_r integer, p_c integer, p_k integer) returns integer[]
language sql immutable as $$
  select coalesce(array_agg((p_r + r) * p_n + p_c + c), '{}')
    from generate_series(0, p_k - 1) r, generate_series(0, p_k - 1) c
$$;

-- The boxes a shaped page cuts out.
create function public.games_dots_cut(p_shape text, p_n integer) returns integer[]
language plpgsql volatile set search_path = public as $$
declare k integer; w integer;
begin
  if p_shape = 'L' then
    k := p_n / 2;
    return games_dots_block(p_n, case when random() < 0.5 then 0 else p_n - k end,
                            case when random() < 0.5 then 0 else p_n - k end, k);
  end if;
  if p_shape = 'frame' then
    w := case when p_n = 5 then 1 else 2 end;
    return games_dots_block(p_n, w, w, p_n - 2 * w);
  end if;
  if p_shape = 'cross' then
    k := p_n / 3;
    return games_dots_block(p_n, 0, 0, k) || games_dots_block(p_n, 0, p_n - k, k)
        || games_dots_block(p_n, p_n - k, 0, k) || games_dots_block(p_n, p_n - k, p_n - k, k);
  end if;
  if p_n % 2 = 1 then
    return games_dots_block(p_n, p_n / 2, p_n / 2, 1);
  end if;
  return games_dots_block(p_n, p_n / 2 - 1, p_n / 2 - 1, 2);
end $$;

-- The line opposite through the middle of the page.
create function public.games_dots_mirror(p_n integer, p_edge integer) returns integer
language sql immutable as $$
  select case when p_edge < p_n * (p_n + 1)
              then (p_n - p_edge / p_n) * p_n + (p_n - 1 - p_edge % p_n)
              else p_n * (p_n + 1) + (p_n - 1 - (p_edge - p_n * (p_n + 1)) / (p_n + 1)) * (p_n + 1)
                   + (p_n - (p_edge - p_n * (p_n + 1)) % (p_n + 1)) end
$$;

-- A fresh page for a round: {n, lines, boxes, gold, clock, misere, shape}.
create function public.games_dots_board(p_mode text, p_seats integer) returns jsonb
language plpgsql volatile set search_path = public as $$
declare
  v_n integer := p_seats + 2 + case when p_mode = 'shapes' then 1 else 0 end;
  v_lines text; v_boxes text; v_gold integer[] := '{}'; v_shape text;
  b integer; e integer; m integer; v_tries integer := 0;
begin
  v_lines := repeat('.', 2 * v_n * (v_n + 1));
  v_boxes := repeat('.', v_n * v_n);
  if p_mode = 'shapes' then
    v_shape := (array['L', 'frame', 'cross', 'hole'])[1 + floor(random() * 4)::integer];
    foreach b in array games_dots_cut(v_shape, v_n) loop
      v_boxes := overlay(v_boxes placing '#' from b + 1 for 1);
    end loop;
    for e in 0 .. length(v_lines) - 1 loop
      if not exists (select 1 from unnest(games_dots_boxes(v_n, e)) x where substr(v_boxes, x + 1, 1) <> '#') then
        v_lines := overlay(v_lines placing '#' from e + 1 for 1);
      end if;
    end loop;
  elsif p_mode = 'gold' then
    v_gold := array(select x from generate_series(0, v_n * v_n - 1) x where x < v_n * v_n - 1 - x
                     order by random() limit case when p_seats = 4 then 3 else 2 end);
    v_gold := v_gold || array(select v_n * v_n - 1 - x from unnest(v_gold) x);
  elsif p_mode = 'inked' then
    while length(v_lines) - length(replace(v_lines, '~', '')) < 2 * (v_n / 2 + 1) and v_tries < 1000 loop
      v_tries := v_tries + 1;
      e := floor(random() * length(v_lines))::integer;
      m := games_dots_mirror(v_n, e);
      continue when e = m or substr(v_lines, e + 1, 1) <> '.' or substr(v_lines, m + 1, 1) <> '.';
      continue when exists (select 1 from unnest(games_dots_boxes(v_n, e)) x
                             where x = any (games_dots_boxes(v_n, m)));
      continue when exists (select 1 from unnest(games_dots_boxes(v_n, e) || games_dots_boxes(v_n, m)) x,
                                         unnest(games_dots_sides(v_n, x)) s
                             where substr(v_lines, s + 1, 1) = '~');
      v_lines := overlay(overlay(v_lines placing '~' from e + 1 for 1) placing '~' from m + 1 for 1);
    end loop;
  end if;
  return jsonb_build_object('n', v_n, 'lines', v_lines, 'boxes', v_boxes, 'gold', to_jsonb(v_gold),
                            'clock', case when p_mode = 'blitz' then 5 else 15 end,
                            'misere', p_mode = 'misere', 'shape', v_shape);
end $$;

-- Everything a new round needs: its board, tools, blueprint cards, and the blot phase.
create function public.games_dots_round(p_rmode text, p_seats integer) returns jsonb
language plpgsql volatile set search_path = public as $$
declare v_cards jsonb := '{}'::jsonb; v_tools jsonb := '{}'::jsonb; k integer;
begin
  for k in 1 .. p_seats loop
    if p_rmode = 'blueprints' then
      v_cards := v_cards || jsonb_build_object(k::text, (select jsonb_agg(s) from (
                   select s from unnest(array['I', 'O', 'T', 'S', 'L']) s order by random() limit 2) x));
    end if;
    if p_rmode = 'tools' then
      v_tools := v_tools || jsonb_build_object(k::text, jsonb_build_object('eraser', true, 'highlight', true));
    end if;
  end loop;
  return games_dots_board(p_rmode, p_seats) || jsonb_build_object(
    'rmode', p_rmode, 'hl', '[]'::jsonb, 'tools', v_tools, 'cards_done', '{}'::jsonb, 'last', null,
    'phase', case when p_rmode = 'blots' then 'blot' else 'play' end,
    'secret', jsonb_build_object('cards', v_cards, 'blots', '{}'::jsonb));
end $$;

create function public.games_dots_initial(p_mode text, p_seats integer, p_best integer) returns jsonb
language plpgsql volatile set search_path = public as $$
declare
  v_best integer := coalesce(p_best, 1); v_marks jsonb := '{}'::jsonb; v_sched jsonb; k integer;
begin
  for k in 1 .. p_seats loop
    v_marks := v_marks || jsonb_build_object(k::text, (array['blue', 'red', 'green', 'purple'])[k]);
  end loop;
  v_sched := case when p_mode = 'mixed'
                  then (select jsonb_agg(x order by random()) from unnest(array['classic', 'gold', 'shapes',
                          'inked', 'misere', 'blitz', 'blueprints', 'blots']) x)
                  when p_mode = 'teams' then '["classic"]'::jsonb
                  else jsonb_build_array(p_mode) end;
  return jsonb_build_object(
    'mode', p_mode, 'marks', v_marks, 'best', v_best, 'need', (v_best + 1) / 2,
    'maxr', case when v_best = 1 then 1 else v_best + 2 end, 'wins', '{}'::jsonb, 'pts', '{}'::jsonb,
    'round', 1, 'starter', 1, 'miss', '{}'::jsonb, 'schedule', v_sched, 'teams', p_mode = 'teams',
    'prev', null) || games_dots_round(v_sched->>0, p_seats);
end $$;

-- ── Points and the endgame ──────────────────────────────────────────────────

-- A seat's points this round: boxes (gold or highlighted: 2), +3 a finished blueprint.
create function public.games_dots_points(p_state jsonb, p_seat smallint) returns integer
language sql immutable as $$
  select coalesce((select sum(case when coalesce(p_state->'gold', '[]') @> to_jsonb(i - 1)
                                     or coalesce(p_state->'hl', '[]') @> to_jsonb(i - 1) then 2 else 1 end)
                     from generate_series(1, length(p_state->>'boxes')) i
                    where substr(p_state->>'boxes', i, 1) = p_seat::text), 0)::integer
       + 3 * coalesce(jsonb_array_length(p_state->'cards_done'->p_seat::text), 0)
$$;

-- Every point still to be had: open boxes, unused highlighters, unfinished blueprints.
create function public.games_dots_remaining(p_state jsonb) returns integer
language sql immutable as $$
  select coalesce((select sum(case when coalesce(p_state->'gold', '[]') @> to_jsonb(i - 1)
                                     or coalesce(p_state->'hl', '[]') @> to_jsonb(i - 1) then 2 else 1 end)
                     from generate_series(1, length(p_state->>'boxes')) i
                    where substr(p_state->>'boxes', i, 1) = '.'), 0)::integer
       + coalesce((select count(*) from jsonb_each(coalesce(p_state->'tools', '{}')) t
                    where (t.value->>'highlight')::boolean), 0)::integer
       + 3 * coalesce((select sum(jsonb_array_length(c.value)) from jsonb_each(coalesce(p_state->'secret'->'cards', '{}')) c), 0)::integer
       - 3 * coalesce((select sum(jsonb_array_length(d.value)) from jsonb_each(coalesce(p_state->'cards_done', '{}')) d), 0)::integer
$$;

-- True when the round's result can no longer change.
create function public.games_dots_settled(p_match uuid, p_state jsonb) returns boolean
language plpgsql stable set search_path = public as $$
declare v_teams boolean := coalesce((p_state->>'teams')::boolean, false); v int[]; v_rem integer; k integer;
begin
  v := array(select sum(games_dots_points(p_state, seat))::integer from match_seats
              where match_id = p_match and (out is null or v_teams)
              group by case when v_teams then (seat - 1) % 2 else seat end order by 1);
  k := coalesce(array_length(v, 1), 0);
  if k < 2 then
    return false;
  end if;
  v_rem := games_dots_remaining(p_state);
  if coalesce((p_state->>'misere')::boolean, false) then
    return v[1] + v_rem < v[2];
  end if;
  return v[k] > v[k - 1] + v_rem;
end $$;

-- ── Moves ───────────────────────────────────────────────────────────────────

-- {edge}, {blot: box}, {tool: 'eraser', edge}, {tool: 'highlight', box}.
-- Returns {state, again, done} (or {state, tool} for a tool).
create function public.games_dots_apply(p_state jsonb, p_seat smallint, p_move jsonb) returns jsonb
language plpgsql immutable set search_path = public as $$
declare
  v_n integer := (p_state->>'n')::integer;
  v_lines text := p_state->>'lines';
  v_boxes text := p_state->>'boxes';
  v_seat text := p_seat::text;
  v_state jsonb; v_edge integer; v_box integer; v_tool text; b integer; v_got integer := 0;
  v_hit boolean := false; v_card text; v_done jsonb;
begin
  v_edge := case when jsonb_typeof(p_move->'edge') = 'number' then (p_move->>'edge')::integer end;
  v_box := case when jsonb_typeof(p_move->'box') = 'number' then (p_move->>'box')::integer
                when jsonb_typeof(p_move->'blot') = 'number' then (p_move->>'blot')::integer end;
  if p_move ? 'blot' then
    if coalesce(p_state->>'phase', 'play') <> 'blot' then
      raise exception 'the blots are already picked' using errcode = 'P0001', hint = 'move';
    end if;
    if v_box is null or v_box < 0 or v_box >= v_n * v_n or substr(v_boxes, v_box + 1, 1) <> '.' then
      raise exception 'pick an open box' using errcode = 'P0001', hint = 'move';
    end if;
    return jsonb_build_object('state', jsonb_set(p_state, array['secret', 'blots', v_seat], to_jsonb(v_box)),
                              'again', false, 'done', false);
  end if;
  if coalesce(p_state->>'phase', 'play') = 'blot' then
    raise exception 'blot a box first' using errcode = 'P0001', hint = 'move';
  end if;
  if p_move ? 'tool' then
    v_tool := p_move->>'tool';
    if v_tool not in ('eraser', 'highlight') or not coalesce((p_state->'tools'->v_seat->>v_tool)::boolean, false) then
      raise exception 'you have no % left', v_tool using errcode = 'P0001', hint = 'move';
    end if;
    v_state := p_state;
    if v_tool = 'highlight' then
      if v_box is null or v_box < 0 or v_box >= v_n * v_n or substr(v_boxes, v_box + 1, 1) <> '.'
         or coalesce(p_state->'gold', '[]') @> to_jsonb(v_box) or coalesce(p_state->'hl', '[]') @> to_jsonb(v_box) then
        raise exception 'highlight an open box' using errcode = 'P0001', hint = 'move';
      end if;
      v_state := v_state || jsonb_build_object('hl', coalesce(p_state->'hl', '[]') || to_jsonb(v_box));
    else
      if v_edge is null or v_edge < 0 or v_edge >= length(v_lines) or substr(v_lines, v_edge + 1, 1) in ('.', '#')
         or exists (select 1 from unnest(games_dots_boxes(v_n, v_edge)) x
                     where substr(v_boxes, x + 1, 1) not in ('.', '#')) then
        raise exception 'rub out a line of an open box' using errcode = 'P0001', hint = 'move';
      end if;
      v_state := v_state || jsonb_build_object('lines', overlay(v_lines placing '.' from v_edge + 1 for 1));
    end if;
    return jsonb_build_object('state', jsonb_set(v_state, array['tools', v_seat, v_tool], 'false'::jsonb),
                              'tool', v_tool);
  end if;
  if v_edge is null or v_edge < 0 or v_edge >= length(v_lines) then
    raise exception 'bad move' using errcode = 'P0001', hint = 'move';
  end if;
  if substr(v_lines, v_edge + 1, 1) <> '.' then
    raise exception 'that line is drawn' using errcode = 'P0001', hint = 'move';
  end if;
  v_lines := overlay(v_lines placing v_seat from v_edge + 1 for 1);
  foreach b in array games_dots_boxes(v_n, v_edge) loop
    if substr(v_boxes, b + 1, 1) = '.' and games_dots_drawn(v_lines, v_n, b) = 4 then
      if exists (select 1 from jsonb_each_text(coalesce(p_state->'secret'->'blots', '{}')) x where x.value::integer = b) then
        v_boxes := overlay(v_boxes placing 'x' from b + 1 for 1);     -- a blot: closed, nobody's
        v_hit := true;
      else
        v_boxes := overlay(v_boxes placing v_seat from b + 1 for 1);
        v_got := v_got + 1;
      end if;
    end if;
  end loop;
  v_state := p_state || jsonb_build_object('lines', v_lines, 'boxes', v_boxes, 'last', v_edge);
  v_done := coalesce(p_state->'cards_done'->v_seat, '[]'::jsonb);
  for v_card in select jsonb_array_elements_text(coalesce(p_state->'secret'->'cards'->v_seat, '[]')) loop
    if not v_done ? v_card and games_dots_fits(v_boxes, v_n, v_seat, v_card) then
      v_done := v_done || to_jsonb(v_card);
    end if;
  end loop;
  v_state := v_state || jsonb_build_object('cards_done',
               coalesce(p_state->'cards_done', '{}') || jsonb_build_object(v_seat, v_done));
  return jsonb_build_object('state', v_state, 'again', v_got > 0 and not v_hit,
                            'done', position('.' in v_boxes) = 0);
end $$;

-- Every rotation and mirror image of the five blueprint shapes (the client's boards.SHAPES).
create function public.games_dots_shapes() returns jsonb
language sql immutable as $$
  select '{"I":[[[0,0],[0,1],[0,2],[0,3]],[[0,0],[1,0],[2,0],[3,0]]],"O":[[[0,0],[0,1],[1,0],[1,1]]],"T":[[[0,1],[1,0],[1,1],[2,1]],[[0,1],[1,0],[1,1],[1,2]],[[0,0],[1,0],[1,1],[2,0]],[[0,0],[0,1],[0,2],[1,1]]],"S":[[[0,0],[1,0],[1,1],[2,1]],[[0,1],[0,2],[1,0],[1,1]],[[0,1],[1,0],[1,1],[2,0]],[[0,0],[0,1],[1,1],[1,2]]],"L":[[[0,0],[0,1],[0,2],[1,0]],[[0,0],[0,1],[1,1],[2,1]],[[0,2],[1,0],[1,1],[1,2]],[[0,0],[1,0],[2,0],[2,1]],[[0,0],[1,0],[1,1],[1,2]],[[0,0],[0,1],[1,0],[2,0]],[[0,0],[0,1],[0,2],[1,2]],[[0,1],[1,1],[2,0],[2,1]]]}'::jsonb
$$;

-- True when `p_seat` owns every box of the shape somewhere, any way round.
create function public.games_dots_fits(p_boxes text, p_n integer, p_seat text, p_shape text) returns boolean
language sql immutable set search_path = public as $$
  select exists (
    select 1 from jsonb_array_elements(games_dots_shapes()->p_shape) o,
                  generate_series(0, p_n - 1) r0, generate_series(0, p_n - 1) c0
     where not exists (
       select 1 from jsonb_array_elements(o) cell
        where r0 + (cell->>0)::integer >= p_n or c0 + (cell->>1)::integer >= p_n
           or substr(p_boxes, (r0 + (cell->>0)::integer) * p_n + c0 + (cell->>1)::integer + 1, 1) <> p_seat))
$$;

-- ── The computer ────────────────────────────────────────────────────────────

-- Lines that finish a box now.
create function public.games_dots_takes(p_lines text, p_boxes text, p_n integer) returns integer[]
language sql immutable set search_path = public as $$
  select coalesce(array_agg(distinct e), '{}') from generate_series(0, p_n * p_n - 1) b, unnest(games_dots_sides(p_n, b)) e
   where substr(p_boxes, b + 1, 1) = '.' and games_dots_drawn(p_lines, p_n, b) = 3 and substr(p_lines, e + 1, 1) = '.'
$$;

-- Lines that give no open box a third side.
create function public.games_dots_safe(p_lines text, p_boxes text, p_n integer) returns integer[]
language sql immutable set search_path = public as $$
  select coalesce(array_agg(e), '{}') from generate_series(0, length(p_lines) - 1) e
   where substr(p_lines, e + 1, 1) = '.'
     and not exists (select 1 from unnest(games_dots_boxes(p_n, e)) b
                      where substr(p_boxes, b + 1, 1) = '.' and games_dots_drawn(p_lines, p_n, b) >= 2)
$$;

-- Takes every box that can be taken in a row; returns the page after and how many.
create function public.games_dots_capture(inout p_lines text, inout p_boxes text, p_n integer, out got integer)
language plpgsql immutable set search_path = public as $$
declare b integer; e integer;
begin
  got := 0;
  loop
    select x into b from generate_series(0, p_n * p_n - 1) x
     where substr(p_boxes, x + 1, 1) = '.' and games_dots_drawn(p_lines, p_n, x) = 3 limit 1;
    exit when b is null;
    select s into e from unnest(games_dots_sides(p_n, b)) s where substr(p_lines, s + 1, 1) = '.' limit 1;
    p_lines := overlay(p_lines placing '?' from e + 1 for 1);
    foreach b in array games_dots_boxes(p_n, e) loop
      if substr(p_boxes, b + 1, 1) = '.' and games_dots_drawn(p_lines, p_n, b) = 4 then
        p_boxes := overlay(p_boxes placing '?' from b + 1 for 1);
        got := got + 1;
      end if;
    end loop;
  end loop;
end $$;

-- How many boxes the next player can take in a row after `p_edge` is drawn.
create function public.games_dots_handout(p_lines text, p_boxes text, p_n integer, p_edge integer) returns integer
language plpgsql immutable set search_path = public as $$
declare v_lines text := overlay(p_lines placing '?' from p_edge + 1 for 1); v_boxes text := p_boxes; b integer;
begin
  foreach b in array games_dots_boxes(p_n, p_edge) loop
    if substr(v_boxes, b + 1, 1) = '.' and games_dots_drawn(v_lines, p_n, b) = 4 then
      v_boxes := overlay(v_boxes placing '?' from b + 1 for 1);
    end if;
  end loop;
  return (games_dots_capture(v_lines, v_boxes, p_n)).got;
end $$;

-- With the last two boxes of a chain to take and a long chain still to come:
-- the line that leaves both to the other player, who must then open the long one.
create function public.games_dots_double_deal(p_lines text, p_boxes text, p_n integer) returns integer
language plpgsql immutable set search_path = public as $$
declare c record; v_min integer := 999; e integer; a integer; v_gap integer; b integer; v_far integer[];
begin
  c := games_dots_capture(p_lines, p_boxes, p_n);
  if c.got <> 2 or position('.' in c.p_lines) = 0
     or cardinality(games_dots_safe(c.p_lines, c.p_boxes, p_n)) > 0 then
    return null;
  end if;
  for e in 0 .. length(c.p_lines) - 1 loop
    continue when substr(c.p_lines, e + 1, 1) <> '.';
    v_min := least(v_min, games_dots_handout(c.p_lines, c.p_boxes, p_n, e));
  end loop;
  if v_min < 3 then
    return null;
  end if;
  for a in 0 .. p_n * p_n - 1 loop
    continue when substr(p_boxes, a + 1, 1) <> '.' or games_dots_drawn(p_lines, p_n, a) <> 3;
    select s into v_gap from unnest(games_dots_sides(p_n, a)) s where substr(p_lines, s + 1, 1) = '.' limit 1;
    foreach b in array games_dots_boxes(p_n, v_gap) loop
      continue when b = a or substr(p_boxes, b + 1, 1) <> '.' or games_dots_drawn(p_lines, p_n, b) <> 2;
      v_far := array(select s from unnest(games_dots_sides(p_n, b)) s
                      where substr(p_lines, s + 1, 1) = '.' and s <> v_gap);
      if cardinality(v_far) = 1 and not exists (
           select 1 from unnest(games_dots_boxes(p_n, v_far[1])) d
            where d <> b and substr(p_boxes, d + 1, 1) = '.' and games_dots_drawn(p_lines, p_n, d) = 3) then
        return v_far[1];
      end if;
    end loop;
  end loop;
  return null;
end $$;

-- The computer's line (hard), and with p_keep false the line drawn for a
-- player who ran out of time: a box, else a safe line, else what gives away least.
create function public.games_dots_hard(p_lines text, p_boxes text, p_n integer, p_keep boolean default true)
returns integer
language plpgsql volatile set search_path = public as $$
declare
  v_take integer[] := games_dots_takes(p_lines, p_boxes, p_n); v_safe integer[]; v_dd integer;
  v_best integer := 999; v_pick integer[] := '{}'; e integer; h integer;
begin
  if cardinality(v_take) > 0 then
    if p_keep then
      v_dd := games_dots_double_deal(p_lines, p_boxes, p_n);
      if v_dd is not null then
        return v_dd;
      end if;
    end if;
    return v_take[1 + floor(random() * cardinality(v_take))::integer];
  end if;
  v_safe := games_dots_safe(p_lines, p_boxes, p_n);
  if cardinality(v_safe) > 0 then
    return v_safe[1 + floor(random() * cardinality(v_safe))::integer];
  end if;
  for e in 0 .. length(p_lines) - 1 loop
    continue when substr(p_lines, e + 1, 1) <> '.';
    h := games_dots_handout(p_lines, p_boxes, p_n, e);
    if h < v_best then
      v_best := h; v_pick := array[e];
    elsif h = v_best then
      v_pick := v_pick || e;
    end if;
  end loop;
  return v_pick[1 + floor(random() * cardinality(v_pick))::integer];
end $$;

-- Misère: leave boxes for the others; hand them over where it can.
create function public.games_dots_misere(p_lines text, p_boxes text, p_n integer) returns integer
language plpgsql volatile set search_path = public as $$
declare v_take integer[] := games_dots_takes(p_lines, p_boxes, p_n); v_pick integer[] := '{}'; v_most integer := -1;
        e integer; c integer;
begin
  for e in 0 .. length(p_lines) - 1 loop
    continue when substr(p_lines, e + 1, 1) <> '.' or e = any (v_take);
    select count(*) into c from unnest(games_dots_boxes(p_n, e)) b
     where substr(p_boxes, b + 1, 1) = '.' and games_dots_drawn(p_lines, p_n, b) = 2;
    if c > v_most then
      v_most := c; v_pick := array[e];
    elsif c = v_most then
      v_pick := v_pick || e;
    end if;
  end loop;
  if cardinality(v_pick) = 0 then
    v_pick := v_take;
  end if;
  return v_pick[1 + floor(random() * cardinality(v_pick))::integer];
end $$;

create function public.games_dots_bot2(p_state jsonb, p_seat smallint) returns jsonb
language plpgsql volatile set search_path = public as $$
declare
  v_n integer := (p_state->>'n')::integer; v_lines text := p_state->>'lines'; v_boxes text := p_state->>'boxes';
  b integer;
begin
  if p_state->>'phase' = 'blot' then
    return jsonb_build_object('blot', (select x from generate_series(0, v_n * v_n - 1) x
                                        where substr(v_boxes, x + 1, 1) = '.' order by random() limit 1));
  end if;
  if coalesce((p_state->'tools'->p_seat::text->>'highlight')::boolean, false) then
    select x into b from generate_series(0, v_n * v_n - 1) x
     where substr(v_boxes, x + 1, 1) = '.' and games_dots_drawn(v_lines, v_n, x) = 3
       and not coalesce(p_state->'gold', '[]') @> to_jsonb(x) and not coalesce(p_state->'hl', '[]') @> to_jsonb(x)
     limit 1;
    if b is not null then
      return jsonb_build_object('tool', 'highlight', 'box', b);
    end if;
  end if;
  if coalesce((p_state->>'misere')::boolean, false) then
    return jsonb_build_object('edge', games_dots_misere(v_lines, v_boxes, v_n));
  end if;
  return jsonb_build_object('edge', games_dots_hard(v_lines, v_boxes, v_n));
end $$;

-- ── Turns, rounds and the end ───────────────────────────────────────────────

create function public.games_dots_live(p_match uuid, p_seat smallint) returns smallint
language sql stable set search_path = public as $$
  select case when exists (select 1 from match_seats where match_id = p_match and seat = p_seat and out is null)
              then p_seat else games_next_seat(p_match, p_seat) end
$$;

-- Whose turn is next: the next to pick a blot, the mover again, or the next seat.
create function public.games_dots_next(p_match uuid, p_seat smallint, p_again boolean, p_at timestamptz)
returns void
language plpgsql security definer set search_path = public as $$
declare m matches%rowtype; st jsonb; v_next smallint;
begin
  select * into m from matches where id = p_match for update;
  st := m.state;
  if st->>'phase' = 'blot' then
    select seat into v_next from match_seats
     where match_id = p_match and out is null and not (coalesce(st->'secret'->'blots', '{}') ? seat::text)
     order by (seat <= p_seat), seat limit 1;
    if v_next is null then
      st := st || jsonb_build_object('phase', 'play');
      v_next := games_dots_live(p_match, (st->>'starter')::smallint);
    end if;
  elsif p_again and exists (select 1 from match_seats where match_id = p_match and seat = p_seat and out is null) then
    v_next := p_seat;
  else
    v_next := games_next_seat(p_match, p_seat);
  end if;
  update matches set state = st, turn = v_next, turn_started = p_at,
                     turn_deadline = p_at + make_interval(secs => games_clock(m.game, st)),
                     version = version + 1, updated_at = now()
   where id = p_match;
end $$;

-- A round is over: score it, then end the match or deal the next board after 4 s.
create function public.games_dots_end_round(p_match uuid, p_at timestamptz) returns void
language plpgsql security definer set search_path = public as $$
declare
  m matches%rowtype; st jsonb; r record; v_win smallint; v_round integer; v_starter smallint;
  v_teams boolean; v_misere boolean; v_pts jsonb := '{}'::jsonb; v_tot jsonb; v_wins jsonb;
  v_sched jsonb; v_start timestamptz;
begin
  select * into m from matches where id = p_match for update;
  if m.status <> 'playing' then return; end if;
  st := m.state;
  v_teams := coalesce((st->>'teams')::boolean, false);
  v_misere := coalesce((st->>'misere')::boolean, false);
  for r in select case when v_teams then ((seat - 1) % 2 + 1)::smallint else seat end as who,
                  sum(games_dots_points(st, seat))::integer as pts
             from match_seats where match_id = p_match and (out is null or v_teams) group by 1 loop
    v_pts := v_pts || jsonb_build_object(r.who::text, r.pts);
  end loop;
  select case when count(*) filter (where pts = top) = 1 then min(who) filter (where pts = top) else 0 end
    into v_win
    from (select key::smallint as who, value::integer as pts,
                 case when v_misere then min(value::integer) over () else max(value::integer) over () end as top
            from jsonb_each_text(v_pts)) t;
  v_wins := coalesce(st->'wins', '{}'::jsonb);
  if v_win > 0 then
    v_wins := v_wins || jsonb_build_object(v_win::text, coalesce((v_wins->>v_win::text)::integer, 0) + 1);
  end if;
  v_tot := coalesce(st->'pts', '{}'::jsonb);
  for r in select key, value::integer as v from jsonb_each_text(v_pts) loop
    v_tot := v_tot || jsonb_build_object(r.key, coalesce((v_tot->>r.key)::integer, 0) + r.v);
  end loop;
  v_round := coalesce((st->>'round')::integer, 1);
  st := st || jsonb_build_object('wins', v_wins, 'pts', v_tot, 'prev', jsonb_build_object(
          'round', v_round, 'mode', st->'rmode', 'n', st->'n', 'lines', st->'lines', 'boxes', st->'boxes',
          'gold', st->'gold', 'hl', st->'hl', 'winner', v_win, 'points', v_pts,
          'cards', st->'secret'->'cards', 'blots', st->'secret'->'blots', 'cards_done', st->'cards_done'));
  update matches set state = st where id = p_match;
  if v_win > 0 and (v_wins->>v_win::text)::integer >= coalesce((st->>'need')::integer, 1) then
    perform games_finish(p_match, v_win, 'normal');
    return;
  end if;
  if v_round >= coalesce((st->>'maxr')::integer, 1) then
    -- most round wins, then most points over the series (fewest in a misère series)
    with t as (select key::smallint as who, coalesce((v_wins->>key)::integer, 0) as w,
                      coalesce((v_tot->>key)::integer, 0) * case when st->>'mode' = 'misere' then -1 else 1 end as p
                 from jsonb_each(v_pts)),
         b as (select * from t order by w desc, p desc limit 1)
    select case when (select count(*) from t, b where t.w = b.w and t.p = b.p) = 1
                then (select who from b) else 0 end::smallint
      into v_win;
    perform games_finish(p_match, v_win, 'normal');
    return;
  end if;
  v_starter := games_next_seat(p_match, coalesce((st->>'starter')::smallint, 1::smallint));
  v_sched := coalesce(st->'schedule', '["classic"]'::jsonb);
  st := st || jsonb_build_object('round', v_round + 1, 'starter', v_starter)
            || games_dots_round(v_sched->>(v_round % jsonb_array_length(v_sched)), m.seats);
  v_start := p_at + interval '4 seconds';
  update matches set state = st, turn = v_starter, turn_started = v_start,
                     turn_deadline = v_start + make_interval(secs => games_clock(m.game, st)),
                     version = version + 1, updated_at = now()
   where id = p_match;
end $$;

-- Time ran out: a line is drawn for the player (a blot is picked for them);
-- the third missed turn in a row puts them out.
create function public.games_dots_skip(p_match uuid, p_seat smallint, p_at timestamptz) returns void
language plpgsql security definer set search_path = public as $$
declare m matches%rowtype; st jsonb; v_miss integer; v_out jsonb;
begin
  select * into m from matches where id = p_match for update;
  st := m.state;
  if st->>'phase' = 'blot' then
    v_out := games_dots_apply(st, p_seat, games_dots_bot2(st, p_seat));
  else
    v_miss := coalesce((st->'miss'->>p_seat::text)::integer, 0) + 1;
    if v_miss >= 3 then
      perform games_knock_out(p_match, p_seat, 'timeout', p_at);
      return;
    end if;
    st := st || jsonb_build_object('miss', coalesce(st->'miss', '{}'::jsonb) || jsonb_build_object(p_seat::text, v_miss));
    v_out := games_dots_apply(st, p_seat, jsonb_build_object(
               'edge', games_dots_hard(st->>'lines', st->>'boxes', (st->>'n')::integer, false)));
  end if;
  update matches set state = v_out->'state', version = version + 1, updated_at = now() where id = p_match;
  perform games_after_move(p_match, p_seat, v_out || '{"auto": true}'::jsonb, p_at);
end $$;

create or replace function public.games_clock(p_game text, p_state jsonb) returns integer
language sql immutable set search_path = public as $$
  select case when p_game = 'tictactoe'
              then case when p_state->>'rmode' = 'ultimate' then 15 else 10 end + 2
              when p_game = 'dots'
              then case when p_state->>'phase' = 'blot' then 12 else coalesce((p_state->>'clock')::integer, 15) end + 2
              else games_turn_seconds(p_game) end
$$;

-- ── The shared match functions, now knowing about Dots rounds ───────────────

create or replace function public.games_apply(p_game text, p_state jsonb, p_seat smallint, p_move jsonb) returns jsonb
language plpgsql volatile set search_path = public as $$
declare
  v_g integer; v_lo integer; v_hi integer; v_secret integer; v_wins integer; v_r text; v_state jsonb;
begin
  if p_game = 'tictactoe' then
    return games_ttt_apply(p_state, p_seat, p_move);
  end if;
  if p_game = 'dots' then
    return games_dots_apply(p_state, p_seat, p_move);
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
    return games_dots_bot2(p_state, p_seat);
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
  if m.game = 'dots' then
    if not coalesce((p_out->>'auto')::boolean, false) then     -- a move of their own: they are here
      update matches set state = jsonb_set(state, '{miss}', coalesce(state->'miss', '{}'::jsonb)
                                                            || jsonb_build_object(p_seat::text, 0))
       where id = p_match;
    end if;
    if p_out ? 'tool' then                                      -- a tool is free: still their move, same clock
      update matches set version = version + 1, updated_at = now() where id = p_match;
      return;
    end if;
    if m.state->>'phase' = 'play'
       and (coalesce((p_out->>'done')::boolean, false) or games_dots_settled(p_match, m.state)) then
      perform games_dots_end_round(p_match, p_at);
      return;
    end if;
    perform games_dots_next(p_match, p_seat, coalesce((p_out->>'again')::boolean, false), p_at);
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
      elsif m.game = 'dots' then
        perform games_dots_skip(p_match, m.turn, m.turn_deadline);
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
    if m.game = 'dots' and coalesce((m.state->>'teams')::boolean, false) and v_last is not null then
      v_last := ((v_last - 1) % 2 + 1)::smallint;                          -- the last one's team wins
    end if;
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
  elsif m.game = 'dots' then
    if coalesce((m.state->>'teams')::boolean, false)
       and (select count(distinct (seat - 1) % 2) from match_seats where match_id = p_match and out is null) = 1 then
      perform games_finish(p_match, ((v_last - 1) % 2 + 1)::smallint, p_reason);   -- one team left
    elsif m.turn = p_seat then
      perform games_dots_next(p_match, p_seat, false, p_at);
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
  elsif m.game = 'dots' then
    st := games_dots_initial(coalesce(m.mode, 'classic'), m.seats, m.best);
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

-- Team matches are not rated: no ratings, records or XP change.
create or replace function public.games_finish(p_match uuid, p_winner smallint, p_reason text) returns void
language plpgsql security definer set search_path = public as $$
declare
  m        matches%rowtype;
  v_seats  smallint[]; v_ids uuid[]; v_out boolean[];
  v_r      integer[] := '{}'; v_d integer[] := '{}';
  v_n      integer; i integer; j integer; s numeric; v_sum numeric; v_res text;
begin
  select * into m from matches where id = p_match for update;
  if m.status <> 'playing' then return; end if;
  if m.game = 'dots' and m.mode = 'teams' then
    update matches set status = 'over', winner = p_winner, end_reason = p_reason,
                       turn = null, turn_started = null, turn_deadline = null,
                       version = version + 1, updated_at = now()
     where id = p_match;
    return;
  end if;
  select array_agg(seat order by seat), array_agg(player_id order by seat), array_agg(out is not null order by seat)
    into v_seats, v_ids, v_out
    from match_seats where match_id = p_match and not bot;
  v_n := coalesce(array_length(v_seats, 1), 0);
  for i in 1 .. v_n loop
    perform games_ensure_stats(v_ids[i], m.game);
    v_r[i] := (select rating from game_stats where player_id = v_ids[i] and game = m.game);
  end loop;
  for i in 1 .. v_n loop
    v_sum := 0;
    for j in 1 .. v_n loop
      continue when i = j;
      s := case when v_seats[i] = p_winner then 1
                when v_seats[j] = p_winner then 0
                when v_out[i] and not v_out[j] then 0
                when v_out[j] and not v_out[i] then 1
                else 0.5 end;
      v_sum := v_sum + s - 1 / (1 + power(10, (v_r[j] - v_r[i]) / 400.0));
    end loop;
    v_d[i] := case when v_n > 1 then round(32.0 / (v_n - 1) * v_sum) else 0 end;
    v_res := case when v_seats[i] = p_winner then 'win'
                  when p_winner = 0 and not v_out[i] then 'draw'
                  else 'loss' end;
    update game_stats set
        rating      = rating + v_d[i],
        played      = played + 1,
        wins        = wins   + (v_res = 'win')::int,
        draws       = draws  + (v_res = 'draw')::int,
        losses      = losses + (v_res = 'loss')::int,
        streak      = case when v_res = 'win' then streak + 1 else 0 end,
        best_streak = greatest(best_streak, case when v_res = 'win' then streak + 1 else 0 end)
      where player_id = v_ids[i] and game = m.game;
    update match_seats set delta = v_d[i] where match_id = p_match and seat = v_seats[i];
  end loop;
  update matches set status = 'over', winner = p_winner, end_reason = p_reason,
                     turn = null, turn_started = null, turn_deadline = null,
                     version = version + 1, updated_at = now()
   where id = p_match;
  perform games_progress(p_match);
end $$;

-- ── Client API: Dots boards in quick match and rooms, best of 1, 3 or 5 ────

-- Quick match Dots is classic or the board of the week.
create or replace function public.games_quick_match(p_token text, p_game text, p_seats integer default 2,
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
  if p_game = 'dots' and v_mode not in ('classic', games_dots_week()) then
    raise exception 'quick match has classic and this week''s board' using errcode = 'P0001', hint = 'match';
  end if;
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

drop function if exists public.games_create_room(text, text, integer, text);
create function public.games_create_room(p_token text, p_game text, p_seats integer default 2,
                                         p_mode text default 'classic', p_best integer default 1) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me    uuid := games_player(p_token);
  v_code  text;
  v_match uuid;
  v_mode  text;
  v_best  smallint;
  i       integer;
begin
  perform games_initial_state(p_game, 2);
  if p_seats is null or p_seats not between 2 and 4 then
    raise exception 'pick 2, 3 or 4 players' using errcode = 'P0001', hint = 'match';
  end if;
  v_mode := games_check_mode(p_game, p_mode, p_seats);
  if p_game = 'dots' then
    if coalesce(p_best, 1) not in (1, 3, 5) then
      raise exception 'pick best of 1, 3 or 5' using errcode = 'P0001', hint = 'match';
    end if;
    v_best := coalesce(p_best, 1);
  end if;
  perform games_tidy();
  perform games_leave_waiting(v_me, p_game, null);
  for i in 1 .. 20 loop
    -- no I or O, so the code cannot be confused with 1 and 0
    v_code := (select string_agg(substr('ABCDEFGHJKLMNPQRSTUVWXYZ', 1 + floor(random() * 24)::int, 1), '')
                 from generate_series(1, 4));
    begin
      insert into matches (game, kind, code, seats, mode, best) values (p_game, 'room', v_code, p_seats, v_mode, v_best)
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

-- A rematch keeps the mode and the series length.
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
    insert into matches (game, kind, seats, mode, best) values (m.game, m.kind, m.seats, m.mode, m.best)
    returning id into v_new;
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

-- The view adds `mine`: the caller's own blueprint cards and blot.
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
    'winner', m.winner, 'end_reason', m.end_reason, 'mode', m.mode, 'best', m.best,
    'mine', case when m.game = 'dots' then jsonb_build_object(
                   'cards', m.state->'secret'->'cards'->v_seat::text,
                   'blot', m.state->'secret'->'blots'->v_seat::text) end,
    'ms_left', case when m.turn_deadline is null then null
                    else greatest(0, floor(extract(epoch from (m.turn_deadline - now())) * 1000))::bigint end,
    'waited_ms', floor(extract(epoch from (now() - m.created_at)) * 1000)::bigint,
    'host', games_host(p_match) = p_player,
    'players', (select jsonb_agg(jsonb_build_object(
                   'seat', s.seat, 'username', p.username,
                   'rating', case when s.bot then null else coalesce(g.rating, 1000) end,
                   'bot', s.bot, 'out', s.out, 'delta', s.delta, 'rematch', s.rematch,
                   'mark', m.state->'marks'->>s.seat::text,
                   'rank', case when s.bot then null else games_rank(p.xp) end,
                   'look', case when s.bot or games_look_min(p.look) > p.xp then 'classic' else p.look end,
                   'sticker', s.sticker,
                   'sticker_ms', case when s.sticker_at is null then null
                                      else floor(extract(epoch from (now() - s.sticker_at)) * 1000)::bigint end,
                   'xp_gain', s.xp_gain, 'rank_up', s.rank_up, 'goals_done', s.goals_done) order by s.seat)
                  from match_seats s
                  left join players p on p.id = s.player_id
                  left join game_stats g on g.player_id = s.player_id and g.game = m.game
                 where s.match_id = m.id),
    'rating', coalesce((select rating from game_stats where player_id = p_player and game = m.game), 1000),
    'next_match', m.next_match,
    'crown', m.crown,
    'h2h', case when m.seats = 2 then
             (select games_h2h(m.game, p_player, o.player_id) from match_seats o
               where o.match_id = m.id and o.seat <> v_seat and not o.bot and o.player_id is not null) end);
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
  public.games_create_room(text, text, integer, text, integer),
  public.games_join_room(text, text, text),
  public.games_start_now(text, uuid),
  public.games_poll(text, uuid),
  public.games_move(text, uuid, jsonb),
  public.games_leave(text, uuid),
  public.games_rematch(text, uuid),
  public.games_snake_end(text, uuid, integer),
  public.games_lobby(text, text),
  public.games_set_look(text, text),
  public.games_react(text, uuid, text),
  public.games_revenge(text, uuid),
  public.games_answer_challenge(text, uuid, boolean)
to anon, authenticated;
