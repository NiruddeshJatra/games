-- 0003: matches for 2 to 4 players, computer players in empty seats, and
-- ratings for more than two people.
--
-- The old two-seat `matches` table is kept, renamed to `matches_v1`, so past
-- games are not lost; new matches go in the tables below. Accounts and
-- game_stats are untouched.

drop function if exists public.games_quick_match(text, text);
drop function if exists public.games_create_room(text, text);
drop function if exists public.games_join_room(text, text, text);
drop function if exists public.games_poll(text, uuid);
drop function if exists public.games_move(text, uuid, jsonb);
drop function if exists public.games_leave(text, uuid);
drop function if exists public.games_rematch(text, uuid);
drop function if exists public.games_view(uuid, uuid);
drop function if exists public.games_check_clock(uuid);
drop function if exists public.games_start(uuid);
drop function if exists public.games_finish(uuid, smallint, text);
drop function if exists public.games_apply(text, jsonb, smallint, jsonb);
drop function if exists public.games_initial_state(text, smallint);
alter table public.matches rename to matches_v1;
alter index public.matches_open_code rename to matches_v1_open_code;
alter index public.matches_waiting rename to matches_v1_waiting;
alter index public.matches_p1 rename to matches_v1_p1;
alter index public.matches_p2 rename to matches_v1_p2;
alter index public.matches_pkey rename to matches_v1_pkey;

-- ── Tables ──────────────────────────────────────────────────────────────────

create table public.matches (
  id             uuid primary key default gen_random_uuid(),
  game           text not null check (game in ('tictactoe','snake','dots','guess')),
  kind           text not null check (kind in ('quick','room')),
  code           text,
  seats          smallint not null default 2 check (seats between 2 and 4),
  status         text not null default 'waiting' check (status in ('waiting','playing','over','cancelled')),
  state          jsonb not null default '{}'::jsonb,
  turn           smallint,
  version        integer not null default 0,
  winner         smallint check (winner between 0 and 4),     -- 0 = draw, else the winning seat
  end_reason     text,
  turn_started   timestamptz,
  turn_deadline  timestamptz,
  next_match     uuid,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now()
);
create unique index matches_open_code on public.matches (code) where status = 'waiting';
create index matches_waiting on public.matches (game, kind, seats, created_at) where status = 'waiting';
create index matches_playing on public.matches (turn_deadline) where status = 'playing';

-- One row per seat. A seat holds a person, or a computer player (bot).
create table public.match_seats (
  match_id   uuid not null references public.matches (id) on delete cascade,
  seat       smallint not null check (seat between 1 and 14),  -- 11-14 only for a moment while shuffling
  player_id  uuid references public.players (id) on delete cascade,
  bot        boolean not null default false,
  out        text check (out in ('timeout','resign')),
  delta      integer,
  rematch    boolean not null default false,
  joined_at  timestamptz not null default now(),
  last_seen  timestamptz not null default now(),
  primary key (match_id, seat),
  check (bot = (player_id is null))
);
create unique index match_seats_person on public.match_seats (match_id, player_id) where player_id is not null;
create index match_seats_player on public.match_seats (player_id);

alter table public.matches     enable row level security;
alter table public.match_seats enable row level security;
revoke all on public.matches, public.match_seats from anon, authenticated;

-- ── Tic Tac Toe rules (n x n board, three in a row) ────────────────────────

create function public.games_board_size(p_seats integer) returns integer
language sql immutable set search_path = public as $$
  select case p_seats when 2 then 3 when 3 then 4 else 5 end
$$;

-- The three cells of a line of `p_mark`, or null.
create function public.games_ttt_line(p_board text, p_n integer, p_mark text) returns integer[]
language plpgsql immutable set search_path = public as $$
declare
  i integer; k integer; r integer; c integer; dr integer; dc integer; r2 integer; c2 integer;
begin
  for i in 0 .. p_n * p_n - 1 loop
    continue when substr(p_board, i + 1, 1) <> p_mark;
    r := i / p_n; c := i % p_n;
    for k in 1 .. 4 loop
      dr := (array[0, 1, 1, 1])[k]; dc := (array[1, 0, 1, -1])[k];
      r2 := r + 2 * dr; c2 := c + 2 * dc;
      if r2 between 0 and p_n - 1 and c2 between 0 and p_n - 1
         and substr(p_board, (r + dr) * p_n + c + dc + 1, 1) = p_mark
         and substr(p_board, r2 * p_n + c2 + 1, 1) = p_mark then
        return array[i, (r + dr) * p_n + c + dc, r2 * p_n + c2];
      end if;
    end loop;
  end loop;
  return null;
end $$;

-- The computer's move: win if it can, block (next player first), else the
-- empty cell in the most lines no opponent has marked.
create function public.games_ttt_bot(p_board text, p_n integer, p_me text, p_others text[]) returns integer
language plpgsql volatile set search_path = public as $$
declare
  i integer; k integer; off integer; r integer; c integer; dr integer; dc integer;
  r0 integer; c0 integer; j integer; ok boolean; v_score integer; v_best integer := -1;
  v_picks integer[] := '{}'; o text;
begin
  for i in 0 .. p_n * p_n - 1 loop
    if substr(p_board, i + 1, 1) = '.'
       and games_ttt_line(overlay(p_board placing p_me from i + 1 for 1), p_n, p_me) is not null then
      return i;
    end if;
  end loop;
  foreach o in array coalesce(p_others, '{}') loop
    for i in 0 .. p_n * p_n - 1 loop
      if substr(p_board, i + 1, 1) = '.'
         and games_ttt_line(overlay(p_board placing o from i + 1 for 1), p_n, o) is not null then
        return i;
      end if;
    end loop;
  end loop;
  for i in 0 .. p_n * p_n - 1 loop
    continue when substr(p_board, i + 1, 1) <> '.';
    r := i / p_n; c := i % p_n; v_score := 0;
    for k in 1 .. 4 loop
      dr := (array[0, 1, 1, 1])[k]; dc := (array[1, 0, 1, -1])[k];
      for off in 0 .. 2 loop
        r0 := r - off * dr; c0 := c - off * dc;
        continue when r0 not between 0 and p_n - 1 or c0 not between 0 and p_n - 1
                   or r0 + 2 * dr not between 0 and p_n - 1 or c0 + 2 * dc not between 0 and p_n - 1;
        ok := true;
        for j in 0 .. 2 loop
          if substr(p_board, (r0 + j * dr) * p_n + c0 + j * dc + 1, 1) not in ('.', p_me) then
            ok := false;
          end if;
        end loop;
        if ok then v_score := v_score + 1; end if;
      end loop;
    end loop;
    if v_score > v_best then
      v_best := v_score; v_picks := array[i];
    elsif v_score = v_best then
      v_picks := v_picks || i;
    end if;
  end loop;
  return v_picks[1 + floor(random() * array_length(v_picks, 1))::int];
end $$;

create function public.games_initial_state(p_game text, p_seats integer) returns jsonb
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
  raise exception 'game % is not online yet', p_game using errcode = 'P0001', hint = 'match';
end $$;

-- Applies one move. Returns {state, result}: result is null while the game
-- goes on, 0 for a full board, or the seat that made a line.
create function public.games_apply(p_game text, p_state jsonb, p_seat smallint, p_move jsonb) returns jsonb
language plpgsql immutable set search_path = public as $$
declare
  v_n integer; v_board text; v_cell integer; v_mark text; v_state jsonb; v_line integer[];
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
  raise exception 'game % is not online yet', p_game using errcode = 'P0001', hint = 'match';
end $$;

-- ── Match helpers (not callable by clients) ────────────────────────────────

-- The next seat still in the game after `p_after`, going round the table.
create function public.games_next_seat(p_match uuid, p_after smallint) returns smallint
language sql stable set search_path = public as $$
  select seat from match_seats
   where match_id = p_match and out is null
   order by (seat <= p_after), seat
   limit 1
$$;

-- Ends a match and updates every person's record. Ratings are pairwise Elo
-- between the people (bots do not count), K = 32 / (people - 1): the winner
-- beats everyone, an out player loses to anyone still in, the rest draw.
create function public.games_finish(p_match uuid, p_winner smallint, p_reason text) returns void
language plpgsql security definer set search_path = public as $$
declare
  m        matches%rowtype;
  v_seats  smallint[]; v_ids uuid[]; v_out boolean[];
  v_r      integer[] := '{}'; v_d integer[] := '{}';
  v_n      integer; i integer; j integer; s numeric; v_sum numeric; v_res text;
begin
  select * into m from matches where id = p_match for update;
  if m.status <> 'playing' then return; end if;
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
end $$;

-- After a move: end the match, or pass the turn on.
create function public.games_after_move(p_match uuid, p_seat smallint, p_result smallint, p_at timestamptz)
returns void
language plpgsql security definer set search_path = public as $$
declare
  m matches%rowtype;
begin
  if p_result is not null then
    perform games_finish(p_match, p_result, 'normal');
    return;
  end if;
  select * into m from matches where id = p_match;
  update matches set turn = games_next_seat(p_match, p_seat), turn_started = p_at,
                     turn_deadline = p_at + make_interval(secs => games_turn_seconds(m.game)),
                     version = version + 1, updated_at = now()
   where id = p_match;
end $$;

-- A player is out (ran out of time or left). The rest play on; the last one
-- in wins, and the match ends if no person is left in it.
create function public.games_knock_out(p_match uuid, p_seat smallint, p_reason text, p_at timestamptz)
returns void
language plpgsql security definer set search_path = public as $$
declare
  m        matches%rowtype;
  v_left   integer;
  v_people integer;
  v_last   smallint;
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
  elsif m.turn = p_seat then
    update matches set turn = games_next_seat(p_match, p_seat), turn_started = p_at,
                       turn_deadline = p_at + make_interval(secs => games_turn_seconds(m.game)),
                       version = version + 1, updated_at = now()
     where id = p_match;
  else
    update matches set version = version + 1, updated_at = now() where id = p_match;
  end if;
end $$;

-- Brings a match up to date: computer players move (0.8 s after their turn
-- starts) and players whose clock ran out are knocked out. When nobody looked
-- for a while it catches up in one go, using the times things were due.
create function public.games_advance(p_match uuid) returns void
language plpgsql security definer set search_path = public as $$
declare
  m        matches%rowtype;
  v_bot    boolean;
  v_others text[];
  v_cell   integer;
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
      v_cell := games_ttt_bot(m.state->>'board', (m.state->>'n')::integer,
                              m.state->'marks'->>m.turn::text, v_others);
      v_out := games_apply(m.game, m.state, m.turn, jsonb_build_object('cell', v_cell));
      update matches set state = v_out->'state', version = version + 1, updated_at = now() where id = p_match;
      perform games_after_move(p_match, m.turn, (v_out->>'result')::smallint, v_at);
    elsif m.turn_deadline < now() then
      perform games_knock_out(p_match, m.turn, 'timeout', m.turn_deadline);
    else
      exit;
    end if;
  end loop;
end $$;

-- Shuffles who sits where (so who goes first is random) and starts the match.
create function public.games_start(p_match uuid) returns void
language plpgsql security definer set search_path = public as $$
declare
  m matches%rowtype;
begin
  select * into m from matches where id = p_match for update;
  update match_seats set seat = seat + 10 where match_id = p_match;
  with o as (select seat, row_number() over (order by random()) as k
               from match_seats where match_id = p_match)
  update match_seats s set seat = o.k from o where s.match_id = p_match and s.seat = o.seat;
  update matches set
      status = 'playing', code = null,
      state = games_initial_state(m.game, m.seats),
      turn = 1, turn_started = now(),
      turn_deadline = now() + make_interval(secs => games_turn_seconds(m.game)),
      version = version + 1, updated_at = now()
   where id = p_match;
end $$;

create function public.games_free_seat(p_match uuid) returns smallint
language sql stable set search_path = public as $$
  select min(k)::smallint from matches m, generate_series(1, 4) k
   where m.id = p_match and k <= m.seats
     and not exists (select 1 from match_seats s where s.match_id = p_match and s.seat = k)
$$;

-- Waiting seats stay only while their person keeps checking on them.
create function public.games_drop_stale(p_match uuid) returns void
language plpgsql security definer set search_path = public as $$
begin
  with d as (
    delete from match_seats s using matches m
     where m.id = s.match_id and m.status = 'waiting' and not s.bot
       and s.last_seen < now() - interval '15 seconds'
       and (p_match is null or m.id = p_match)
    returning s.match_id)
  update matches set version = version + 1, updated_at = now() where id in (select match_id from d);
  update matches m set status = 'cancelled', version = version + 1, updated_at = now()
   where m.status = 'waiting' and (p_match is null or m.id = p_match)
     and not exists (select 1 from match_seats s where s.match_id = m.id);
end $$;

-- General tidying, run when someone looks for a game.
create function public.games_tidy() returns void
language plpgsql security definer set search_path = public as $$
declare
  v_id uuid;
begin
  perform games_drop_stale(null);
  for v_id in select id from matches
               where status = 'playing' and turn_deadline < now() - interval '5 seconds'
               order by turn_deadline limit 20 loop
    perform games_advance(v_id);
  end loop;
end $$;

-- Takes a person out of every table of this game that has not started.
create function public.games_leave_waiting(p_player uuid, p_game text, p_keep uuid) returns void
language plpgsql security definer set search_path = public as $$
declare
  v_id uuid;
begin
  for v_id in select m.id from matches m join match_seats s on s.match_id = m.id
               where m.status = 'waiting' and m.game = p_game and s.player_id = p_player
                 and m.id is distinct from p_keep loop
    delete from match_seats where match_id = v_id and player_id = p_player;
    update matches set version = version + 1, updated_at = now(),
                       status = case when exists (select 1 from match_seats where match_id = v_id)
                                     then status else 'cancelled' end
     where id = v_id;
  end loop;
end $$;

-- What one player may see of a match.
create function public.games_view(p_match uuid, p_player uuid) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  m       matches%rowtype;
  v_seat  smallint;
  v_host  uuid;
begin
  select * into m from matches where id = p_match;
  if m.id is null then
    raise exception 'match not found' using errcode = 'P0001', hint = 'match';
  end if;
  select seat into v_seat from match_seats where match_id = p_match and player_id = p_player;
  if v_seat is null then
    raise exception 'not your match' using errcode = 'P0001', hint = 'match';
  end if;
  select player_id into v_host from match_seats
   where match_id = p_match and not bot order by joined_at limit 1;
  return jsonb_build_object(
    'id', m.id, 'game', m.game, 'kind', m.kind, 'code', m.code, 'seats', m.seats,
    'status', m.status, 'you', v_seat, 'turn', m.turn, 'state', m.state, 'version', m.version,
    'winner', m.winner, 'end_reason', m.end_reason,
    'ms_left', case when m.turn_deadline is null then null
                    else greatest(0, floor(extract(epoch from (m.turn_deadline - now())) * 1000))::bigint end,
    'waited_ms', floor(extract(epoch from (now() - m.created_at)) * 1000)::bigint,
    'host', v_host = p_player,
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

-- ── Client API ──────────────────────────────────────────────────────────────

-- Joins the oldest open table for this many players, or opens one.
create function public.games_quick_match(p_token text, p_game text, p_seats integer default 2) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me    uuid := games_player(p_token);
  v_match uuid;
begin
  perform games_initial_state(p_game, 2);    -- rejects games that are not online yet
  if p_seats is null or p_seats not between 2 and 4 then
    raise exception 'pick 2, 3 or 4 players' using errcode = 'P0001', hint = 'match';
  end if;
  perform games_tidy();
  select m.id into v_match from matches m join match_seats s on s.match_id = m.id
   where m.status = 'waiting' and m.kind = 'quick' and m.game = p_game and m.seats = p_seats
     and s.player_id = v_me
   limit 1;
  perform games_leave_waiting(v_me, p_game, v_match);
  if v_match is not null then
    update match_seats set last_seen = now() where match_id = v_match and player_id = v_me;
    return games_view(v_match, v_me);
  end if;

  select m.id into v_match from matches m
   where m.status = 'waiting' and m.kind = 'quick' and m.game = p_game and m.seats = p_seats
     and (select count(*) from match_seats s where s.match_id = m.id) < m.seats
   order by m.created_at
   limit 1 for update skip locked;
  if v_match is null then
    insert into matches (game, kind, seats) values (p_game, 'quick', p_seats) returning id into v_match;
  end if;
  insert into match_seats (match_id, seat, player_id) values (v_match, games_free_seat(v_match), v_me);
  update matches set version = version + 1, updated_at = now() where id = v_match;
  perform games_ensure_stats(v_me, p_game);
  if (select count(*) from match_seats where match_id = v_match) = p_seats then
    perform games_start(v_match);
  end if;
  return games_view(v_match, v_me);
end $$;

-- Opens a private table with a 4-letter code for friends to join.
create function public.games_create_room(p_token text, p_game text, p_seats integer default 2) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me    uuid := games_player(p_token);
  v_code  text;
  v_match uuid;
  i       integer;
begin
  perform games_initial_state(p_game, 2);
  if p_seats is null or p_seats not between 2 and 4 then
    raise exception 'pick 2, 3 or 4 players' using errcode = 'P0001', hint = 'match';
  end if;
  perform games_tidy();
  perform games_leave_waiting(v_me, p_game, null);
  for i in 1 .. 20 loop
    -- no I or O, so the code cannot be confused with 1 and 0
    v_code := (select string_agg(substr('ABCDEFGHJKLMNPQRSTUVWXYZ', 1 + floor(random() * 24)::int, 1), '')
                 from generate_series(1, 4));
    begin
      insert into matches (game, kind, code, seats) values (p_game, 'room', v_code, p_seats)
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

create function public.games_join_room(p_token text, p_game text, p_code text) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me    uuid := games_player(p_token);
  m       matches%rowtype;
begin
  perform games_drop_stale(null);
  select * into m from matches
   where status = 'waiting' and kind = 'room' and code = upper(trim(coalesce(p_code, '')))
   for update;
  if m.id is null or m.game <> p_game
     or (select count(*) from match_seats where match_id = m.id) >= m.seats then
    raise exception 'no table with that code' using errcode = 'P0001', hint = 'code';
  end if;
  if exists (select 1 from match_seats where match_id = m.id and player_id = v_me) then
    update match_seats set last_seen = now() where match_id = m.id and player_id = v_me;
    return games_view(m.id, v_me);
  end if;
  perform games_leave_waiting(v_me, p_game, m.id);
  insert into match_seats (match_id, seat, player_id) values (m.id, games_free_seat(m.id), v_me);
  update matches set version = version + 1, updated_at = now() where id = m.id;
  perform games_ensure_stats(v_me, p_game);
  if (select count(*) from match_seats where match_id = m.id) = m.seats then
    perform games_start(m.id);
  end if;
  return games_view(m.id, v_me);
end $$;

-- The host starts before the table is full; computer players take the empty
-- seats. Needs two people, and for a quick match 30 seconds of waiting.
create function public.games_start_now(p_token text, p_match uuid) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me    uuid := games_player(p_token);
  m       matches%rowtype;
  v_seat  smallint;
begin
  select * into m from matches where id = p_match for update;
  if m.id is null or not exists (select 1 from match_seats where match_id = p_match and player_id = v_me) then
    raise exception 'not your match' using errcode = 'P0001', hint = 'match';
  end if;
  if m.status <> 'waiting' then
    raise exception 'this game has already started' using errcode = 'P0001', hint = 'match';
  end if;
  if (select player_id from match_seats where match_id = p_match and not bot order by joined_at limit 1) <> v_me then
    raise exception 'only the first player can start early' using errcode = 'P0001', hint = 'match';
  end if;
  if (select count(*) from match_seats where match_id = p_match) < 2 then
    raise exception 'wait for at least one more player' using errcode = 'P0001', hint = 'match';
  end if;
  if m.kind = 'quick' and m.created_at > now() - interval '30 seconds' then
    raise exception 'give others 30 seconds to join first' using errcode = 'P0001', hint = 'match';
  end if;
  loop
    v_seat := games_free_seat(p_match);
    exit when v_seat is null;
    insert into match_seats (match_id, seat, bot) values (p_match, v_seat, true);
  end loop;
  perform games_start(p_match);
  return games_view(p_match, v_me);
end $$;

-- Called about once a second by each client while a match screen is open.
create function public.games_poll(p_token text, p_match uuid) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me uuid := games_player(p_token);
begin
  update match_seats set last_seen = now() where match_id = p_match and player_id = v_me;
  perform games_drop_stale(p_match);
  perform games_advance(p_match);
  return games_view(p_match, v_me);
end $$;

create function public.games_move(p_token text, p_match uuid, p_move jsonb) returns jsonb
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
  perform games_after_move(p_match, s.seat, (v_out->>'result')::smallint, now());
  return games_view(p_match, v_me);
end $$;

-- Leaving: gives up a seat nobody has started on, or leaves a game in
-- progress (that counts as a loss; with 3-4 players the rest play on).
create function public.games_leave(p_token text, p_match uuid) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me    uuid := games_player(p_token);
  m       matches%rowtype;
  s       match_seats%rowtype;
begin
  select * into m from matches where id = p_match for update;
  select * into s from match_seats where match_id = p_match and player_id = v_me;
  if m.id is null or s.seat is null then
    raise exception 'not your match' using errcode = 'P0001', hint = 'match';
  end if;
  if m.status = 'waiting' then
    perform games_leave_waiting(v_me, m.game, null);
  elsif m.status = 'playing' and s.out is null then
    perform games_knock_out(p_match, s.seat, 'resign', now());
  end if;
  return jsonb_build_object('ok', true);
end $$;

-- Asks for a rematch; once every person still at the table asks, a fresh
-- match starts. Seats of people who left go to computer players.
create function public.games_rematch(p_token text, p_match uuid) returns jsonb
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
    insert into matches (game, kind, seats) values (m.game, m.kind, m.seats) returning id into v_new;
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

-- ── Who may call what ───────────────────────────────────────────────────────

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
