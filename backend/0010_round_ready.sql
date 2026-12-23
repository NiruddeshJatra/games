-- A break between rounds, and what the round card shows (docs/superpowers/specs/2026-12-23-round-card-design.md).
--
-- After a round the next one starts 15 seconds later, or a second after every
-- person still in has pressed "next round" (games_ready). A move by whoever is
-- on turn also starts it, so older apps, which never press, still play on.
-- state.ready lists the seats that pressed; it is there only during a break.
-- state.tally collects the round being played (hidden from players) and
-- state.rounds keeps one line per finished round:
--   w: who won (0 a draw), s: seconds, mv: moves per seat, slow: slowest move
--   per person, g: Dots' scoring moves as [seat, boxes, turn], miss: Guess's
--   closest miss per seat.

-- Called for every move, before anything else happens to it.
create function public.games_note_move(p_match uuid, p_seat smallint, p_out jsonb, p_at timestamptz) returns void
language plpgsql security definer set search_path = public as $$
declare
  m matches%rowtype; t jsonb; k text := p_seat::text; v_got integer; v_turn integer; v_took numeric;
begin
  select * into m from matches where id = p_match for update;
  t := coalesce(m.state->'tally', '{}'::jsonb);
  if not t ? 't0' then
    t := t || jsonb_build_object('t0', extract(epoch from least(p_at, m.turn_started)));
  end if;
  if not p_out ? 'tool' then
    if not coalesce((p_out->>'auto')::boolean, false) then
      t := t || jsonb_build_object('mv', coalesce(t->'mv', '{}'::jsonb)
                || jsonb_build_object(k, coalesce((t->'mv'->>k)::integer, 0) + 1));
      if exists (select 1 from match_seats where match_id = p_match and seat = p_seat and not bot) then
        v_took := round(greatest(0, extract(epoch from (p_at - m.turn_started))), 1);
        t := t || jsonb_build_object('slow', coalesce(t->'slow', '{}'::jsonb)
                  || jsonb_build_object(k, greatest(v_took, (t->'slow'->>k)::numeric)));
      end if;
    end if;
    if m.game = 'dots' then
      v_turn := coalesce((t->>'turn')::integer, 0);
      v_got := length(m.state->>'boxes') - length(replace(m.state->>'boxes', k, ''))
               - coalesce((select sum((g->>1)::integer) from jsonb_array_elements(t->'g') g where g->>0 = k), 0);
      if v_got > 0 then
        t := t || jsonb_build_object('g', coalesce(t->'g', '[]'::jsonb)
                  || jsonb_build_array(jsonb_build_array(k, v_got, v_turn)));
      else
        t := t || jsonb_build_object('turn', v_turn + 1);
      end if;
    end if;
  end if;
  update matches set state = state - 'ready' || jsonb_build_object('tally', t) where id = p_match;
end $$;

-- The state with the round just finished written into state.rounds.
create function public.games_round_log(p_state jsonb, p_winner smallint, p_at timestamptz) returns jsonb
language plpgsql stable set search_path = public as $$
declare t jsonb := coalesce(p_state->'tally', '{}'::jsonb); v_round jsonb;
begin
  v_round := jsonb_build_object('w', p_winner,
    's', greatest(0, round(extract(epoch from p_at) - coalesce((t->>'t0')::numeric, extract(epoch from p_at)))),
    'mv', coalesce(t->'mv', '{}'::jsonb), 'slow', coalesce(t->'slow', '{}'::jsonb));
  if p_state ? 'boxes' then
    v_round := v_round || jsonb_build_object('g', coalesce(t->'g', '[]'::jsonb));
  end if;
  if jsonb_typeof(p_state->'reveal') = 'object' then
    v_round := v_round || jsonb_build_object('miss', (
      select coalesce(jsonb_object_agg(s, d), '{}'::jsonb)
        from (select e->>'s' as s, min(abs((e->>'g')::integer - (p_state->'reveal'->>'secret')::integer)) as d
                from jsonb_array_elements(p_state->'reveal'->'log') e where e->>'r' <> 'hit' group by 1) x));
  end if;
  return p_state - 'tally' || jsonb_build_object('rounds', coalesce(p_state->'rounds', '[]'::jsonb) || jsonb_build_array(v_round));
end $$;

-- Everyone still in is ready: the round starts in a second.
create function public.games_ready_go(p_match uuid) returns void
language plpgsql security definer set search_path = public as $$
declare m matches%rowtype; v_start timestamptz := now() + interval '1 second';
begin
  select * into m from matches where id = p_match for update;
  if m.status <> 'playing' or not m.state ? 'ready' or m.turn_started <= v_start
     or exists (select 1 from match_seats where match_id = p_match and not bot and out is null
                   and not m.state->'ready' @> to_jsonb(seat::integer)) then
    return;
  end if;
  update matches set state = state - 'ready', turn_started = v_start,
                     turn_deadline = turn_deadline - (turn_started - v_start),
                     version = version + 1, updated_at = now()
   where id = p_match;
end $$;

-- "next round" on the round card. Pressing it twice, or late, does nothing.
create function public.games_ready(p_token text, p_match uuid) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me uuid := games_player(p_token); m matches%rowtype; s match_seats%rowtype;
begin
  perform games_advance(p_match);
  select * into m from matches where id = p_match for update;
  select * into s from match_seats where match_id = p_match and player_id = v_me;
  if m.id is null or s.seat is null then
    raise exception 'not your match' using errcode = 'P0001', hint = 'match';
  end if;
  if m.status = 'playing' and s.out is null and m.state ? 'ready'
     and not m.state->'ready' @> to_jsonb(s.seat::integer) then
    update matches set state = jsonb_set(state, '{ready}', (state->'ready') || to_jsonb(s.seat::integer)),
                       version = version + 1, updated_at = now()
     where id = p_match;
    perform games_ready_go(p_match);
  end if;
  return games_view(p_match, v_me);
end $$;

-- ── The shared functions again, with the break and the log ─────────────────

create or replace function public.games_ttt_end_round(p_match uuid, p_winner smallint, p_at timestamptz) returns void
language plpgsql security definer set search_path = public as $$
declare
  m matches%rowtype; st jsonb; v_wins jsonb; v_top integer; v_ties integer; v_best smallint;
  v_round integer; v_sched jsonb; v_starter smallint; v_in integer[]; v_start timestamptz;
  v_who uuid;
begin
  select * into m from matches where id = p_match for update;
  if m.status <> 'playing' then return; end if;
  -- round goals: a person winning a round of a match with at least two people
  select player_id into v_who from match_seats where match_id = p_match and seat = p_winner and not bot;
  if p_winner > 0 and v_who is not null and games_people(p_match) >= 2 then
    perform games_goal_bump(p_match, p_winner, v_who, 'rounds');
    if m.state->>'rmode' in ('misere', 'gravity', 'ultimate') then
      perform games_goal_bump(p_match, p_winner, v_who, 'round_' || (m.state->>'rmode'));
    end if;
  end if;
  st := games_round_log(m.state, p_winner, p_at);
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
  st := st || jsonb_build_object('round', v_round + 1, 'starter', v_starter, 'line', null, 'ready', '[]'::jsonb)
            || games_ttt_round(v_sched->>(v_round % jsonb_array_length(v_sched)), m.seats, v_in);
  v_start := p_at + interval '16 seconds';
  update matches set state = st, turn = v_starter, turn_started = v_start,
                     turn_deadline = v_start + make_interval(secs => games_clock(m.game, st)),
                     version = version + 1, updated_at = now()
   where id = p_match;
end $$;

create or replace function public.games_dots_end_round(p_match uuid, p_at timestamptz) returns void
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
  st := games_round_log(st, v_win, p_at);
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
  st := st || jsonb_build_object('round', v_round + 1, 'starter', v_starter, 'ready', '[]'::jsonb)
            || games_dots_round(v_sched->>(v_round % jsonb_array_length(v_sched)), m.seats);
  v_start := p_at + interval '16 seconds';
  update matches set state = st, turn = v_starter, turn_started = v_start,
                     turn_deadline = v_start + make_interval(secs => games_clock(m.game, st)),
                     version = version + 1, updated_at = now()
   where id = p_match;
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
  v_start timestamptz := p_at;
begin
  perform games_note_move(p_match, p_seat, p_out, p_at);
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
    update matches set state = games_round_log(m.state, (p_out->>'result')::smallint, p_at) where id = p_match;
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
    v_start := p_at + interval '16 seconds';
    update matches set state = games_round_log(m.state, p_seat, p_at)
                               || jsonb_build_object('starter', v_next, 'ready', '[]'::jsonb)
     where id = p_match;
  elsif coalesce((p_out->>'again')::boolean, false)
        and exists (select 1 from match_seats where match_id = p_match and seat = p_seat and out is null) then
    v_next := p_seat;
  else
    v_next := games_next_seat(p_match, p_seat);
  end if;
  update matches set turn = v_next, turn_started = v_start,
                     turn_deadline = v_start + make_interval(secs => games_turn_seconds(m.game)),
                     version = version + 1, updated_at = now()
   where id = p_match;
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
  v_from   timestamptz := p_at;                          -- when the next player's turn begins
begin
  select * into m from matches where id = p_match for update;
  if m.status <> 'playing' then return; end if;
  if m.state ? 'ready' and m.turn_started > p_at then     -- between rounds: the break goes on
    v_from := m.turn_started;
  end if;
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
      update matches set turn = games_ttt_next(st, p_seat), turn_started = v_from,
                         turn_deadline = v_from + make_interval(secs => games_clock(m.game, st)),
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
      perform games_dots_next(p_match, p_seat, false, v_from);
    else
      update matches set version = version + 1, updated_at = now() where id = p_match;
    end if;
  elsif m.turn = p_seat then
    update matches set turn = games_next_seat(p_match, p_seat), turn_started = v_from,
                       turn_deadline = v_from + make_interval(secs => games_turn_seconds(m.game)),
                       version = version + 1, updated_at = now()
     where id = p_match;
  else
    update matches set version = version + 1, updated_at = now() where id = p_match;
  end if;
  perform games_ready_go(p_match);                        -- maybe it was only them we waited for
end $$;

-- starts_ms: how long until the turn on the board begins (a break, or a board being drawn).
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
    'status', m.status, 'you', v_seat, 'turn', m.turn, 'state', m.state - 'secret' - 'tally', 'version', m.version,
    'winner', m.winner, 'end_reason', m.end_reason, 'mode', m.mode, 'best', m.best,
    'mine', case when m.game = 'dots' then jsonb_build_object(
                   'cards', m.state->'secret'->'cards'->v_seat::text,
                   'blot', m.state->'secret'->'blots'->v_seat::text) end,
    'ms_left', case when m.turn_deadline is null then null
                    else greatest(0, floor(extract(epoch from (m.turn_deadline - now())) * 1000))::bigint end,
    'starts_ms', floor(greatest(0, coalesce(extract(epoch from (m.turn_started - now())), 0)) * 1000)::bigint,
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
  public.games_ready(text, uuid),
  public.games_leave(text, uuid),
  public.games_rematch(text, uuid),
  public.games_snake_end(text, uuid, integer),
  public.games_lobby(text, text),
  public.games_set_look(text, text),
  public.games_react(text, uuid, text),
  public.games_revenge(text, uuid),
  public.games_answer_challenge(text, uuid, boolean)
to anon, authenticated;
