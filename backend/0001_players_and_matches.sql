-- Shared accounts, ratings and online matches for the niruddeshjatra games.
-- Lives in the ArcZero Supabase project next to ArcZero's own `scores` table.
--
-- Clients never touch these tables directly: RLS is on with no policies and
-- table privileges are revoked. Everything goes through the SECURITY DEFINER
-- functions at the bottom, called as /rest/v1/rpc/<name> with the anon key.
-- A player is identified by a session token handed out by games_signup /
-- games_login; only its sha256 is stored.

-- ── Tables ──────────────────────────────────────────────────────────────────

create table public.players (
  id             uuid primary key default gen_random_uuid(),
  username       text not null check (username ~ '^[A-Za-z0-9_]{3,16}$'),
  pass_hash      text not null,
  failed_logins  integer not null default 0,
  locked_until   timestamptz,
  created_at     timestamptz not null default now()
);
create unique index players_username_ci on public.players (lower(username));

create table public.player_sessions (
  token_hash  text primary key,
  player_id   uuid not null references public.players (id) on delete cascade,
  created_at  timestamptz not null default now(),
  last_used   timestamptz not null default now()
);
create index player_sessions_player on public.player_sessions (player_id);

create table public.game_stats (
  player_id    uuid not null references public.players (id) on delete cascade,
  game         text not null check (game in ('tictactoe','snake','dots','guess','arczero')),
  rating       integer not null default 1000,
  played       integer not null default 0,
  wins         integer not null default 0,
  draws        integer not null default 0,
  losses       integer not null default 0,
  streak       integer not null default 0,
  best_streak  integer not null default 0,
  primary key (player_id, game)
);
create index game_stats_rating on public.game_stats (game, rating desc);

create table public.matches (
  id             uuid primary key default gen_random_uuid(),
  game           text not null check (game in ('tictactoe','snake','dots','guess')),
  kind           text not null check (kind in ('quick','room')),
  code           text,
  status         text not null default 'waiting' check (status in ('waiting','playing','over','cancelled')),
  p1             uuid not null references public.players (id) on delete cascade,
  p2             uuid references public.players (id) on delete cascade,
  state          jsonb not null default '{}'::jsonb,
  turn           smallint,
  version        integer not null default 0,
  winner         smallint check (winner in (0,1,2)),
  end_reason     text,
  delta1         integer,
  delta2         integer,
  turn_deadline  timestamptz,
  rematch1       boolean not null default false,
  rematch2       boolean not null default false,
  next_match     uuid,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now()
);
create unique index matches_open_code on public.matches (code) where status = 'waiting';
create index matches_waiting on public.matches (game, kind, created_at) where status = 'waiting';
create index matches_p1 on public.matches (p1);
create index matches_p2 on public.matches (p2);

alter table public.players          enable row level security;
alter table public.player_sessions  enable row level security;
alter table public.game_stats       enable row level security;
alter table public.matches          enable row level security;
revoke all on public.players, public.player_sessions, public.game_stats, public.matches
  from anon, authenticated;

-- ── Internal helpers (not callable by clients) ─────────────────────────────

create function public.games_turn_seconds(p_game text) returns integer
language sql immutable as $$
  select case p_game when 'guess' then 45 else 30 end
$$;

create function public.games_player(p_token text) returns uuid
language plpgsql security definer set search_path = public, extensions as $$
declare
  v_player uuid;
begin
  update player_sessions set last_used = now()
   where token_hash = encode(digest(coalesce(p_token, ''), 'sha256'), 'hex')
   returning player_id into v_player;
  if v_player is null then
    raise exception 'not signed in' using errcode = 'P0001', hint = 'auth';
  end if;
  return v_player;
end $$;

create function public.games_new_session(p_player uuid) returns text
language plpgsql security definer set search_path = public, extensions as $$
declare
  v_token text := encode(gen_random_bytes(24), 'hex');
begin
  insert into player_sessions (token_hash, player_id)
  values (encode(digest(v_token, 'sha256'), 'hex'), p_player);
  -- keep the newest 10 sessions per player (one per device is plenty)
  delete from player_sessions
   where player_id = p_player
     and token_hash not in (select token_hash from player_sessions
                             where player_id = p_player
                             order by last_used desc limit 10);
  return v_token;
end $$;

create function public.games_ensure_stats(p_player uuid, p_game text) returns void
language sql security definer set search_path = public as $$
  insert into game_stats (player_id, game) values (p_player, p_game)
  on conflict do nothing
$$;

-- Per-game rules. Each returns the starting state, or applies one move.
-- games_apply returns {state, turn, result} where result is null while the
-- game goes on, 0 for a draw, or the winning side (1 or 2).

create function public.games_initial_state(p_game text, p_first smallint) returns jsonb
language plpgsql as $$
begin
  if p_game = 'tictactoe' then
    -- whoever moves first plays X
    return jsonb_build_object(
      'board', '.........',
      'marks', jsonb_build_object(p_first::text, 'X', (3 - p_first)::text, 'O'),
      'last', null, 'line', null);
  end if;
  raise exception 'game % is not online yet', p_game;
end $$;

create function public.games_apply(p_game text, p_state jsonb, p_side smallint, p_move jsonb)
returns jsonb
language plpgsql as $$
declare
  v_board  text;
  v_cell   integer;
  v_mark   text;
  v_lines  integer[] := array[0,1,2, 3,4,5, 6,7,8, 0,3,6, 1,4,7, 2,5,8, 0,4,8, 2,4,6];
  i        integer;
  v_state  jsonb;
begin
  if p_game = 'tictactoe' then
    v_board := p_state->>'board';
    v_cell  := (p_move->>'cell')::integer;
    if v_cell is null or v_cell < 0 or v_cell > 8 then
      raise exception 'bad move' using errcode = 'P0001', hint = 'move';
    end if;
    if substr(v_board, v_cell + 1, 1) <> '.' then
      raise exception 'that square is taken' using errcode = 'P0001', hint = 'move';
    end if;
    v_mark  := p_state->'marks'->>p_side::text;
    v_board := overlay(v_board placing v_mark from v_cell + 1 for 1);
    v_state := p_state || jsonb_build_object('board', v_board, 'last', v_cell);
    for i in 0..7 loop
      if substr(v_board, v_lines[i*3+1] + 1, 1) = v_mark
         and substr(v_board, v_lines[i*3+2] + 1, 1) = v_mark
         and substr(v_board, v_lines[i*3+3] + 1, 1) = v_mark then
        return jsonb_build_object(
          'state', v_state || jsonb_build_object('line',
                     jsonb_build_array(v_lines[i*3+1], v_lines[i*3+2], v_lines[i*3+3])),
          'turn', null, 'result', p_side);
      end if;
    end loop;
    if position('.' in v_board) = 0 then
      return jsonb_build_object('state', v_state, 'turn', null, 'result', 0);
    end if;
    return jsonb_build_object('state', v_state, 'turn', 3 - p_side, 'result', null);
  end if;
  raise exception 'game % is not online yet', p_game;
end $$;

-- Ends a match and updates both players' records (Elo, K = 32).
create function public.games_finish(p_match uuid, p_winner smallint, p_reason text) returns void
language plpgsql security definer set search_path = public as $$
declare
  m      matches%rowtype;
  r1     integer;
  r2     integer;
  s1     numeric;
  e1     numeric;
  d1     integer;
begin
  select * into m from matches where id = p_match for update;
  if m.status <> 'playing' then return; end if;

  perform games_ensure_stats(m.p1, m.game);
  perform games_ensure_stats(m.p2, m.game);
  select rating into r1 from game_stats where player_id = m.p1 and game = m.game;
  select rating into r2 from game_stats where player_id = m.p2 and game = m.game;

  s1 := case p_winner when 1 then 1 when 2 then 0 else 0.5 end;
  e1 := 1 / (1 + power(10, (r2 - r1) / 400.0));
  d1 := round(32 * (s1 - e1));

  update game_stats set
      rating      = rating + d1,
      played      = played + 1,
      wins        = wins   + (p_winner = 1)::int,
      draws       = draws  + (p_winner = 0)::int,
      losses      = losses + (p_winner = 2)::int,
      streak      = case when p_winner = 1 then streak + 1 else 0 end,
      best_streak = greatest(best_streak, case when p_winner = 1 then streak + 1 else 0 end)
    where player_id = m.p1 and game = m.game;
  update game_stats set
      rating      = rating - d1,
      played      = played + 1,
      wins        = wins   + (p_winner = 2)::int,
      draws       = draws  + (p_winner = 0)::int,
      losses      = losses + (p_winner = 1)::int,
      streak      = case when p_winner = 2 then streak + 1 else 0 end,
      best_streak = greatest(best_streak, case when p_winner = 2 then streak + 1 else 0 end)
    where player_id = m.p2 and game = m.game;

  update matches set status = 'over', winner = p_winner, end_reason = p_reason,
                     turn = null, turn_deadline = null, delta1 = d1, delta2 = -d1,
                     version = version + 1, updated_at = now()
   where id = p_match;
end $$;

-- Starts a match once both seats are filled.
create function public.games_start(p_match uuid) returns void
language plpgsql security definer set search_path = public as $$
declare
  m       matches%rowtype;
  v_first smallint := (1 + floor(random() * 2))::smallint;
begin
  select * into m from matches where id = p_match for update;
  update matches set
      status = 'playing',
      code = null,
      state = games_initial_state(m.game, v_first),
      turn = v_first,
      turn_deadline = now() + make_interval(secs => games_turn_seconds(m.game)),
      version = version + 1,
      updated_at = now()
   where id = p_match;
end $$;

-- Ends a match whose player on turn ran out of time.
create function public.games_check_clock(p_match uuid) returns void
language plpgsql security definer set search_path = public as $$
declare
  m matches%rowtype;
begin
  select * into m from matches where id = p_match;
  if m.status = 'playing' and m.turn_deadline < now() then
    perform games_finish(p_match, (3 - m.turn)::smallint, 'timeout');
  end if;
end $$;

-- What one player is allowed to see of a match.
create function public.games_view(p_match uuid, p_player uuid) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  m       matches%rowtype;
  v_side  smallint;
  v_opp   uuid;
  v_name  text;
  v_rate  integer;
  v_mine  integer;
begin
  select * into m from matches where id = p_match;
  if m.id is null then
    raise exception 'match not found' using errcode = 'P0001', hint = 'match';
  end if;
  v_side := case when m.p1 = p_player then 1 when m.p2 = p_player then 2 end;
  if v_side is null then
    raise exception 'not your match' using errcode = 'P0001', hint = 'match';
  end if;
  v_opp := case v_side when 1 then m.p2 else m.p1 end;
  if v_opp is not null then
    select p.username, coalesce(s.rating, 1000) into v_name, v_rate
      from players p left join game_stats s on s.player_id = p.id and s.game = m.game
     where p.id = v_opp;
  end if;
  select coalesce((select rating from game_stats where player_id = p_player and game = m.game), 1000)
    into v_mine;

  return jsonb_build_object(
    'id', m.id, 'game', m.game, 'kind', m.kind, 'code', m.code, 'status', m.status,
    'you', v_side, 'turn', m.turn, 'state', m.state, 'version', m.version,
    'winner', m.winner, 'end_reason', m.end_reason,
    'delta', case v_side when 1 then m.delta1 else m.delta2 end,
    'ms_left', case when m.turn_deadline is null then null
                    else greatest(0, floor(extract(epoch from (m.turn_deadline - now())) * 1000))::bigint end,
    'opponent', case when v_opp is null then null
                     else jsonb_build_object('username', v_name, 'rating', v_rate) end,
    'rating', v_mine,
    'rematch', jsonb_build_object(
        'you',  case v_side when 1 then m.rematch1 else m.rematch2 end,
        'them', case v_side when 1 then m.rematch2 else m.rematch1 end),
    'next_match', m.next_match);
end $$;

-- ── Client API ──────────────────────────────────────────────────────────────

create function public.games_signup(p_username text, p_password text) returns jsonb
language plpgsql security definer set search_path = public, extensions as $$
declare
  v_id uuid;
begin
  if p_username is null or p_username !~ '^[A-Za-z0-9_]{3,16}$' then
    raise exception 'usernames are 3-16 letters, numbers or _' using errcode = 'P0001', hint = 'username';
  end if;
  if p_password is null or length(p_password) < 6 or length(p_password) > 72 then
    raise exception 'passwords need at least 6 characters' using errcode = 'P0001', hint = 'password';
  end if;
  if exists (select 1 from players where lower(username) = lower(p_username)) then
    raise exception 'that username is taken' using errcode = 'P0001', hint = 'username';
  end if;
  insert into players (username, pass_hash)
  values (p_username, crypt(p_password, gen_salt('bf', 10)))
  returning id into v_id;
  return jsonb_build_object('token', games_new_session(v_id), 'username', p_username);
exception when unique_violation then
  raise exception 'that username is taken' using errcode = 'P0001', hint = 'username';
end $$;

create function public.games_login(p_username text, p_password text) returns jsonb
language plpgsql security definer set search_path = public, extensions as $$
declare
  p players%rowtype;
begin
  select * into p from players where lower(username) = lower(coalesce(p_username, ''));
  if p.id is null then
    raise exception 'wrong username or password' using errcode = 'P0001', hint = 'login';
  end if;
  if p.locked_until is not null and p.locked_until > now() then
    raise exception 'too many tries, wait a minute' using errcode = 'P0001', hint = 'login';
  end if;
  if p.pass_hash <> crypt(coalesce(p_password, ''), p.pass_hash) then
    update players set
        failed_logins = case when failed_logins >= 4 then 0 else failed_logins + 1 end,
        locked_until  = case when failed_logins >= 4 then now() + interval '1 minute' else locked_until end
     where id = p.id;
    raise exception 'wrong username or password' using errcode = 'P0001', hint = 'login';
  end if;
  update players set failed_logins = 0, locked_until = null where id = p.id;
  return jsonb_build_object('token', games_new_session(p.id), 'username', p.username);
end $$;

create function public.games_logout(p_token text) returns jsonb
language plpgsql security definer set search_path = public, extensions as $$
begin
  delete from player_sessions
   where token_hash = encode(digest(coalesce(p_token, ''), 'sha256'), 'hex');
  return jsonb_build_object('ok', true);
end $$;

-- Public profile: one row per game the player has a record in.
create function public.games_profile(p_username text) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  p players%rowtype;
begin
  select * into p from players where lower(username) = lower(coalesce(p_username, ''));
  if p.id is null then
    raise exception 'no such player' using errcode = 'P0001', hint = 'profile';
  end if;
  return jsonb_build_object(
    'username', p.username,
    'joined', p.created_at,
    'games', coalesce((
      select jsonb_object_agg(game, jsonb_build_object(
               'rating', rating, 'played', played, 'wins', wins, 'draws', draws,
               'losses', losses, 'streak', streak, 'best_streak', best_streak,
               'rank', (select count(*) + 1 from game_stats o
                         where o.game = s.game and o.played > 0 and o.rating > s.rating)))
        from game_stats s where s.player_id = p.id), '{}'::jsonb));
end $$;

create function public.games_me(p_token text) returns jsonb
language plpgsql security definer set search_path = public as $$
begin
  return games_profile((select username from players where id = games_player(p_token)));
end $$;

-- Top players of one game by rating, or of all games ('all') by total wins.
create function public.games_leaderboard(p_game text, p_limit integer default 50) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_limit integer := least(greatest(coalesce(p_limit, 50), 1), 100);
begin
  if p_game = 'all' then
    return coalesce((
      select jsonb_agg(row_to_json(t) order by t.rank) from (
        select row_number() over (order by sum(s.wins) desc, sum(s.played) asc, min(p.created_at)) as rank,
               p.username, sum(s.wins)::int as wins, sum(s.played)::int as played
          from game_stats s join players p on p.id = s.player_id
         where s.played > 0
         group by p.id, p.username
         order by 1 limit v_limit) t), '[]'::jsonb);
  end if;
  return coalesce((
    select jsonb_agg(row_to_json(t) order by t.rank) from (
      select row_number() over (order by s.rating desc, s.wins desc, p.created_at) as rank,
             p.username, s.rating, s.wins, s.draws, s.losses, s.played, s.best_streak
        from game_stats s join players p on p.id = s.player_id
       where s.game = p_game and s.played > 0
       order by 1 limit v_limit) t), '[]'::jsonb);
end $$;

-- Pairs the player with whoever has been waiting longest, or opens a seat.
create function public.games_quick_match(p_token text, p_game text) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me    uuid := games_player(p_token);
  v_match uuid;
begin
  perform games_initial_state(p_game, 1::smallint);   -- rejects games that are not online yet
  -- drop seats nobody has checked on lately
  update matches set status = 'cancelled', updated_at = now()
   where status = 'waiting' and kind = 'quick' and updated_at < now() - interval '15 seconds';

  select id into v_match from matches
   where status = 'waiting' and kind = 'quick' and game = p_game and p1 <> v_me
   order by created_at
   limit 1 for update skip locked;
  if v_match is not null then
    update matches set p2 = v_me where id = v_match;
    perform games_ensure_stats(v_me, p_game);
    perform games_start(v_match);
    return games_view(v_match, v_me);
  end if;

  select id into v_match from matches
   where status = 'waiting' and kind = 'quick' and game = p_game and p1 = v_me
   limit 1;
  if v_match is null then
    insert into matches (game, kind, p1) values (p_game, 'quick', v_me) returning id into v_match;
    perform games_ensure_stats(v_me, p_game);
  end if;
  return games_view(v_match, v_me);
end $$;

-- Opens a private table with a 4-letter code for a friend to join.
create function public.games_create_room(p_token text, p_game text) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me    uuid := games_player(p_token);
  v_code  text;
  v_match uuid;
  i       integer;
begin
  perform games_initial_state(p_game, 1::smallint);
  update matches set status = 'cancelled', updated_at = now()
   where status = 'waiting' and kind = 'room' and updated_at < now() - interval '10 minutes';
  for i in 1..20 loop
    -- no I or O, so the code cannot be confused with 1 and 0
    v_code := (select string_agg(substr('ABCDEFGHJKLMNPQRSTUVWXYZ', 1 + floor(random() * 24)::int, 1), '')
                 from generate_series(1, 4));
    begin
      insert into matches (game, kind, code, p1) values (p_game, 'room', v_code, v_me)
      returning id into v_match;
      exit;
    exception when unique_violation then
      v_match := null;
    end;
  end loop;
  if v_match is null then
    raise exception 'could not open a table, try again' using errcode = 'P0001', hint = 'room';
  end if;
  perform games_ensure_stats(v_me, p_game);
  return games_view(v_match, v_me);
end $$;

create function public.games_join_room(p_token text, p_game text, p_code text) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me    uuid := games_player(p_token);
  m       matches%rowtype;
begin
  select * into m from matches
   where status = 'waiting' and kind = 'room' and code = upper(trim(coalesce(p_code, '')))
   for update;
  if m.id is null or m.game <> p_game then
    raise exception 'no table with that code' using errcode = 'P0001', hint = 'code';
  end if;
  if m.p1 = v_me then
    return games_view(m.id, v_me);
  end if;
  update matches set p2 = v_me where id = m.id;
  perform games_ensure_stats(v_me, p_game);
  perform games_start(m.id);
  return games_view(m.id, v_me);
end $$;

-- Called about once a second by each client while a match screen is open.
create function public.games_poll(p_token text, p_match uuid) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me uuid := games_player(p_token);
begin
  -- a waiting seat stays open only while its owner keeps checking on it
  update matches set updated_at = now()
   where id = p_match and status = 'waiting' and p1 = v_me;
  perform games_check_clock(p_match);
  return games_view(p_match, v_me);
end $$;

create function public.games_move(p_token text, p_match uuid, p_move jsonb) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me    uuid := games_player(p_token);
  m       matches%rowtype;
  v_side  smallint;
  v_out   jsonb;
begin
  perform games_check_clock(p_match);
  select * into m from matches where id = p_match for update;
  v_side := case when m.p1 = v_me then 1 when m.p2 = v_me then 2 end;
  if v_side is null then
    raise exception 'not your match' using errcode = 'P0001', hint = 'match';
  end if;
  if m.status <> 'playing' then
    raise exception 'this game is over' using errcode = 'P0001', hint = 'over';
  end if;
  if m.turn <> v_side then
    raise exception 'not your turn' using errcode = 'P0001', hint = 'move';
  end if;

  v_out := games_apply(m.game, m.state, v_side, p_move);
  update matches set
      state = v_out->'state',
      turn = (v_out->>'turn')::smallint,
      turn_deadline = case when v_out->>'turn' is null then null
                           else now() + make_interval(secs => games_turn_seconds(m.game)) end,
      version = version + 1,
      updated_at = now()
   where id = p_match;
  if v_out->>'result' is not null then
    perform games_finish(p_match, (v_out->>'result')::smallint, 'normal');
  end if;
  return games_view(p_match, v_me);
end $$;

-- Leaving: cancels a seat nobody took yet, or concedes a game in progress.
create function public.games_leave(p_token text, p_match uuid) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me    uuid := games_player(p_token);
  m       matches%rowtype;
begin
  select * into m from matches where id = p_match for update;
  if m.p1 <> v_me and m.p2 is distinct from v_me then
    raise exception 'not your match' using errcode = 'P0001', hint = 'match';
  end if;
  if m.status = 'waiting' then
    update matches set status = 'cancelled', version = version + 1, updated_at = now() where id = p_match;
  elsif m.status = 'playing' then
    perform games_finish(p_match, (case when m.p1 = v_me then 2 else 1 end)::smallint, 'resign');
  end if;
  return games_view(p_match, v_me);
end $$;

-- Asks for a rematch; once both players ask, a fresh match starts.
create function public.games_rematch(p_token text, p_match uuid) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me    uuid := games_player(p_token);
  m       matches%rowtype;
  v_new   uuid;
begin
  select * into m from matches where id = p_match for update;
  if m.status <> 'over' then
    raise exception 'this game is still going' using errcode = 'P0001', hint = 'match';
  end if;
  if m.p1 = v_me then
    update matches set rematch1 = true, version = version + 1 where id = p_match;
  elsif m.p2 = v_me then
    update matches set rematch2 = true, version = version + 1 where id = p_match;
  else
    raise exception 'not your match' using errcode = 'P0001', hint = 'match';
  end if;
  select * into m from matches where id = p_match;
  if m.rematch1 and m.rematch2 and m.next_match is null then
    insert into matches (game, kind, p1, p2) values (m.game, m.kind, m.p2, m.p1)
    returning id into v_new;
    perform games_start(v_new);
    update matches set next_match = v_new, version = version + 1 where id = p_match;
  end if;
  return games_view(p_match, v_me);
end $$;

-- ── Who may call what ───────────────────────────────────────────────────────

-- New functions are executable by everyone by default; close all of ours first.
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
  public.games_quick_match(text, text),
  public.games_create_room(text, text),
  public.games_join_room(text, text, text),
  public.games_poll(text, uuid),
  public.games_move(text, uuid, jsonb),
  public.games_leave(text, uuid),
  public.games_rematch(text, uuid)
to anon, authenticated;
