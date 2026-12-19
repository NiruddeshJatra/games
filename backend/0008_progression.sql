-- 0008: progression for every online game: XP and ranks, daily and weekly goals,
-- looks, the crown, head-to-head records, revenge challenges and stickers.
--
-- XP is earned when an online match ends: win 30, draw 15, loss 10; a seat that
-- resigned or timed out earns nothing. Goals pay 50 (daily) and 200 (weekly).
-- Only people earn, and only in matches with at least two people. Rank comes
-- from total XP. Names, colours and goal wording live in engine/progress.py;
-- keep the thresholds and goal keys in step with it.

-- ── XP and ranks ────────────────────────────────────────────────────────────

alter table public.players add column if not exists xp integer not null default 0;
alter table public.players add column if not exists look text not null default 'classic';
alter table public.players drop constraint if exists players_look_check;
alter table public.players add constraint players_look_check
  check (look in ('classic', 'rose', 'sky', 'mint', 'gold'));

alter table public.match_seats add column if not exists xp_gain integer;     -- XP this match paid the seat
alter table public.match_seats add column if not exists rank_up text;        -- the rank reached during it
alter table public.match_seats add column if not exists goals_done jsonb;    -- [{key, period, target}]
alter table public.match_seats add column if not exists sticker text;
alter table public.match_seats add column if not exists sticker_at timestamptz;

alter table public.matches add column if not exists crown text;
alter table public.matches drop constraint if exists matches_crown_check;
alter table public.matches add constraint matches_crown_check check (crown in ('taken', 'defended'));

create function public.games_rank(p_xp integer) returns text
language sql immutable set search_path = public as $$
  select case when p_xp >= 6000 then 'gold ink' when p_xp >= 2500 then 'ink'
              when p_xp >= 1000 then 'pencil' when p_xp >= 300 then 'chalk' else 'chalk dust' end
$$;

-- XP a look needs: each look opens with a rank.
create function public.games_look_min(p_look text) returns integer
language sql immutable set search_path = public as $$
  select case p_look when 'classic' then 0 when 'rose' then 300 when 'sky' then 1000
                     when 'mint' then 2500 when 'gold' then 6000 end
$$;

create function public.games_people(p_match uuid) returns integer
language sql stable set search_path = public as $$
  select count(*)::integer from match_seats where match_id = p_match and not bot
$$;

create function public.games_give_xp(p_match uuid, p_seat smallint, p_player uuid, p_xp integer) returns void
language plpgsql security definer set search_path = public as $$
declare
  v_new integer;
begin
  if coalesce(p_xp, 0) <= 0 or p_player is null then
    return;
  end if;
  update players set xp = xp + p_xp where id = p_player returning xp into v_new;
  update match_seats
     set xp_gain = coalesce(xp_gain, 0) + p_xp,
         rank_up = case when games_rank(v_new - p_xp) <> games_rank(v_new) then games_rank(v_new) else rank_up end
   where match_id = p_match and seat = p_seat;
end $$;

-- Everything a finished match pays out. Called by games_finish.
create function public.games_progress(p_match uuid) returns void
language plpgsql security definer set search_path = public as $$
declare
  m matches%rowtype; s record;
begin
  select * into m from matches where id = p_match;
  if games_people(p_match) < 2 then
    return;
  end if;
  perform games_rivalry(p_match);
  perform games_crown(p_match);
  for s in select seat, player_id, out from match_seats
            where match_id = p_match and not bot and player_id is not null order by player_id loop
    -- player order, not seat order: two finishes sharing players lock their rows in the same order
    continue when s.out is not null;                    -- quitting never pays
    perform games_give_xp(p_match, s.seat, s.player_id,
                          case when s.seat = m.winner then 30 when m.winner = 0 then 15 else 10 end);
    if not exists (select 1 from matches o join match_seats os on os.match_id = o.id
                    where os.player_id = s.player_id and o.game = m.game and o.status = 'over'
                      and o.id <> m.id and o.updated_at >= games_period_from('week')
                      and games_people(o.id) >= 2) then
      perform games_goal_bump(p_match, s.seat, s.player_id, 'games');
    end if;
    perform games_goal_bump(p_match, s.seat, s.player_id, 'play');
    if m.kind = 'room' then
      perform games_goal_bump(p_match, s.seat, s.player_id, 'friend');
    end if;
    if s.seat = m.winner then
      perform games_goal_bump(p_match, s.seat, s.player_id, 'win');
      perform games_goal_bump(p_match, s.seat, s.player_id, 'win_' || m.game);
      if m.seats > 2 then
        perform games_goal_bump(p_match, s.seat, s.player_id, 'win_multi');
      end if;
    end if;
  end loop;
end $$;

-- ── Goals ───────────────────────────────────────────────────────────────────
-- 3 daily goals (UTC day) and 1 weekly goal (UTC week from Monday), the same for
-- everyone: the date picks them from the pools. A player's rows are made the
-- first time they are needed.

create table public.player_goals (
  player_id  uuid not null references public.players (id) on delete cascade,
  period     text not null check (period in ('day', 'week')),
  starts     date not null,
  key        text not null,
  target     integer not null,
  progress   integer not null default 0,
  done       boolean not null default false,
  primary key (player_id, period, starts, key)
);
alter table public.player_goals enable row level security;
revoke all on public.player_goals from anon, authenticated;

create function public.games_period_start(p_period text) returns date
language sql stable set search_path = public as $$
  select case when p_period = 'week' then date_trunc('week', now() at time zone 'utc')::date
              else (now() at time zone 'utc')::date end
$$;

-- The same moment as a timestamptz, for comparing with match times.
create function public.games_period_from(p_period text) returns timestamptz
language sql stable set search_path = public as $$
  select games_period_start(p_period)::timestamp at time zone 'utc'
$$;

create function public.games_goal_keys(p_period text, p_starts date) returns jsonb
language sql immutable set search_path = public as $$
  select coalesce(jsonb_agg(jsonb_build_object('key', key, 'target', target) order by pick), '[]'::jsonb)
    from (select key, target, md5(p_starts::text || key) as pick
            from (values ('day', 'play', 3), ('day', 'win', 2), ('day', 'win_tictactoe', 1),
                         ('day', 'win_dots', 1), ('day', 'win_guess', 1), ('day', 'win_snake', 1),
                         ('day', 'friend', 1), ('day', 'win_multi', 1), ('day', 'rounds', 3),
                         ('day', 'round_misere', 1), ('day', 'round_gravity', 1), ('day', 'round_ultimate', 1),
                         ('week', 'win', 10), ('week', 'play', 15), ('week', 'games', 3), ('week', 'crown', 1))
                   pool(period, key, target)
           where period = p_period
           order by md5(p_starts::text || key)
           limit case when p_period = 'day' then 3 else 1 end) t
$$;

create function public.games_goals_ensure(p_player uuid) returns void
language plpgsql security definer set search_path = public as $$
declare
  v_period text; g jsonb;
begin
  delete from player_goals where player_id = p_player and starts < games_period_start('week') - 7;
  foreach v_period in array array['day', 'week'] loop
    for g in select * from jsonb_array_elements(games_goal_keys(v_period, games_period_start(v_period))) loop
      insert into player_goals (player_id, period, starts, key, target)
      values (p_player, v_period, games_period_start(v_period), g->>'key', (g->>'target')::integer)
      on conflict do nothing;
    end loop;
  end loop;
end $$;

-- Move a player's current goals with this key; a goal reaching its target pays once.
create function public.games_goal_bump(p_match uuid, p_seat smallint, p_player uuid, p_key text,
                                       p_by integer default 1) returns void
language plpgsql security definer set search_path = public as $$
declare
  g player_goals%rowtype;
begin
  if p_player is null then
    return;
  end if;
  perform games_goals_ensure(p_player);
  for g in select * from player_goals
            where player_id = p_player and key = p_key and not done
              and ((period = 'day' and starts = games_period_start('day'))
                   or (period = 'week' and starts = games_period_start('week')))
            for update loop
    update player_goals set progress = least(g.target, g.progress + p_by), done = g.progress + p_by >= g.target
     where player_id = p_player and period = g.period and starts = g.starts and key = g.key;
    if g.progress + p_by >= g.target then
      perform games_give_xp(p_match, p_seat, p_player, case when g.period = 'day' then 50 else 200 end);
      update match_seats
         set goals_done = coalesce(goals_done, '[]'::jsonb)
                          || jsonb_build_array(jsonb_build_object('key', g.key, 'period', g.period, 'target', g.target))
       where match_id = p_match and seat = p_seat;
    end if;
  end loop;
end $$;

-- ── The crown and head-to-head ──────────────────────────────────────────────
-- One crown per game. Only 2-player quick matches between two people move it:
-- invite rooms never do, so friends cannot pass it back and forth. A crown
-- lapses 7 days after its holder last won.

create table public.crowns (
  game      text primary key check (game in ('tictactoe', 'snake', 'dots', 'guess')),
  holder    uuid references public.players (id) on delete set null,
  since     timestamptz,
  defences  integer not null default 0,
  last_win  timestamptz
);
alter table public.crowns enable row level security;
revoke all on public.crowns from anon, authenticated;

-- One row per pair of players per game, the lower id first.
create table public.rivalries (
  game    text not null,
  a       uuid not null references public.players (id) on delete cascade,
  b       uuid not null references public.players (id) on delete cascade,
  a_wins  integer not null default 0,
  b_wins  integer not null default 0,
  draws   integer not null default 0,
  primary key (game, a, b),
  check (a < b)
);
alter table public.rivalries enable row level security;
revoke all on public.rivalries from anon, authenticated;

create function public.games_crown(p_match uuid) returns void
language plpgsql security definer set search_path = public as $$
declare
  m matches%rowtype; c crowns%rowtype; v_win uuid; v_lose uuid;
begin
  select * into m from matches where id = p_match;
  if m.kind <> 'quick' or m.seats <> 2 or coalesce(m.winner, 0) = 0 or games_people(p_match) <> 2 then
    return;
  end if;
  select player_id into v_win from match_seats where match_id = p_match and seat = m.winner;
  select player_id into v_lose from match_seats where match_id = p_match and seat <> m.winner;
  insert into crowns (game) values (m.game) on conflict do nothing;
  select * into c from crowns where game = m.game for update;
  if c.holder = v_win and c.last_win > now() - interval '7 days' then
    update crowns set defences = defences + 1, last_win = now() where game = m.game;
    update matches set crown = 'defended' where id = p_match;
  elsif c.holder is null or c.last_win <= now() - interval '7 days' or c.holder in (v_win, v_lose) then
    update crowns set holder = v_win, since = now(), defences = 0, last_win = now() where game = m.game;
    update matches set crown = 'taken' where id = p_match;
  else
    return;                                    -- someone else holds it
  end if;
  perform games_goal_bump(p_match, m.winner, v_win, 'crown');
end $$;

-- The crown as the lobby shows it, or null when nobody holds a live one.
create function public.games_crown_info(p_game text) returns jsonb
language sql stable security definer set search_path = public as $$
  select jsonb_build_object('holder', p.username, 'defences', c.defences,
                            'days', floor(extract(epoch from now() - c.since) / 86400)::integer)
    from crowns c join players p on p.id = c.holder
   where c.game = p_game and c.last_win > now() - interval '7 days'
$$;

-- p_winner beat p_other, or null for a draw between them.
create function public.games_rival_add(p_game text, p_one uuid, p_other uuid, p_winner uuid) returns void
language plpgsql security definer set search_path = public as $$
declare
  v_a uuid := least(p_one, p_other); v_b uuid := greatest(p_one, p_other);
begin
  insert into rivalries (game, a, b, a_wins, b_wins, draws)
  values (p_game, v_a, v_b, (p_winner is not distinct from v_a)::int, (p_winner is not distinct from v_b)::int,
          (p_winner is null)::int)
  on conflict (game, a, b) do update
     set a_wins = rivalries.a_wins + excluded.a_wins, b_wins = rivalries.b_wins + excluded.b_wins,
         draws = rivalries.draws + excluded.draws;
end $$;

-- 2 players: the pair's result. 3-4 players: the winner beats each other
-- person; a drawn match is a draw for every pair still in it.
create function public.games_rivalry(p_match uuid) returns void
language plpgsql security definer set search_path = public as $$
declare
  m matches%rowtype; v_win uuid; r record;
begin
  select * into m from matches where id = p_match;
  if coalesce(m.winner, 0) = 0 then
    for r in select x.player_id as one, y.player_id as other
               from match_seats x join match_seats y on y.match_id = x.match_id and y.player_id > x.player_id
              where x.match_id = p_match and not x.bot and not y.bot and x.out is null and y.out is null loop
      perform games_rival_add(m.game, r.one, r.other, null);
    end loop;
    return;
  end if;
  select player_id into v_win from match_seats where match_id = p_match and seat = m.winner and not bot;
  if v_win is null then
    return;
  end if;
  for r in select player_id from match_seats
            where match_id = p_match and not bot and player_id is not null and player_id <> v_win loop
    perform games_rival_add(m.game, v_win, r.player_id, v_win);
  end loop;
end $$;

-- A record seen from p_me's side.
create function public.games_h2h(p_game text, p_me uuid, p_them uuid) returns jsonb
language sql stable security definer set search_path = public as $$
  select jsonb_build_object(
           'you', coalesce(case when p_me < p_them then r.a_wins else r.b_wins end, 0),
           'them', coalesce(case when p_me < p_them then r.b_wins else r.a_wins end, 0),
           'draws', coalesce(r.draws, 0))
    from (select 1) one
    left join rivalries r on r.game = p_game and r.a = least(p_me, p_them) and r.b = greatest(p_me, p_them)
$$;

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

create or replace function public.games_profile(p_username text) returns jsonb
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
    'xp', p.xp, 'rank', games_rank(p.xp), 'look', p.look,
    'games', coalesce((
      select jsonb_object_agg(game, jsonb_build_object(
               'rating', rating, 'played', played, 'wins', wins, 'draws', draws,
               'losses', losses, 'streak', streak, 'best_streak', best_streak,
               'rank', (select count(*) + 1 from game_stats o
                         where o.game = s.game and o.played > 0 and o.rating > s.rating)))
        from game_stats s where s.player_id = p.id), '{}'::jsonb));
end $$;

create or replace function public.games_leaderboard(p_game text, p_limit integer default 50) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_limit integer := least(greatest(coalesce(p_limit, 50), 1), 100);
begin
  if p_game = 'all' then
    return coalesce((
      select jsonb_agg(row_to_json(t) order by t.rank) from (
        select row_number() over (order by sum(s.wins) desc, sum(s.played) asc, min(p.created_at)) as rank,
               p.username, sum(s.wins)::int as wins, sum(s.played)::int as played, games_rank(p.xp) as rank_name
          from game_stats s join players p on p.id = s.player_id
         where s.played > 0
         group by p.id, p.username, p.xp
         order by 1 limit v_limit) t), '[]'::jsonb);
  end if;
  return coalesce((
    select jsonb_agg(row_to_json(t) order by t.rank) from (
      select row_number() over (order by s.rating desc, s.wins desc, p.created_at) as rank,
             p.username, s.rating, s.wins, s.draws, s.losses, s.played, s.best_streak, games_rank(p.xp) as rank_name
        from game_stats s join players p on p.id = s.player_id
       where s.game = p_game and s.played > 0
       order by 1 limit v_limit) t), '[]'::jsonb);
end $$;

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

-- ── The lobby: your rank, goals, the crown and challenges to you ───────────

create function public.games_lobby(p_token text, p_game text) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me uuid := games_player(p_token);
  p players%rowtype;
begin
  select * into p from players where id = v_me;
  perform games_goals_ensure(v_me);
  return jsonb_build_object(
    'xp', p.xp, 'rank', games_rank(p.xp), 'look', p.look,
    'next_rank', case when p.xp < 6000 then games_rank(case when p.xp < 300 then 300 when p.xp < 1000 then 1000
                                                             when p.xp < 2500 then 2500 else 6000 end) end,
    'next_at', case when p.xp < 300 then 300 when p.xp < 1000 then 1000 when p.xp < 2500 then 2500
                    when p.xp < 6000 then 6000 end,
    'goals', coalesce((select jsonb_agg(jsonb_build_object('key', key, 'period', period, 'target', target,
                                                           'progress', progress, 'done', done)
                                        order by period, md5(starts::text || key))
                         from player_goals
                        where player_id = v_me
                          and ((period = 'day' and starts = games_period_start('day'))
                               or (period = 'week' and starts = games_period_start('week')))), '[]'::jsonb),
    'crown', games_crown_info(p_game),
    'challenges', coalesce((select jsonb_agg(jsonb_build_object('id', c.id, 'from', p2.username, 'game', c.game,
                                                                'mode', r.mode, 'code', r.code) order by c.created_at)
                              from challenges c join matches r on r.id = c.room
                              join players p2 on p2.id = c.from_player
                             where c.to_player = v_me and c.game = p_game and c.answer is null
                               and c.created_at > now() - interval '10 minutes' and r.status = 'waiting'), '[]'::jsonb));
end $$;

-- ── Looks, stickers and revenge ─────────────────────────────────────────────

create function public.games_set_look(p_token text, p_look text) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me uuid := games_player(p_token);
  v_xp integer;
begin
  if games_look_min(p_look) is null then
    raise exception 'no such look' using errcode = 'P0001', hint = 'look';
  end if;
  select xp into v_xp from players where id = v_me;
  if v_xp < games_look_min(p_look) then
    raise exception 'that look opens at %', games_rank(games_look_min(p_look)) using errcode = 'P0001', hint = 'look';
  end if;
  update players set look = p_look where id = v_me;
  return jsonb_build_object('look', p_look);
end $$;

-- A sticker floats over the sender's name on every screen for a moment.
create function public.games_react(p_token text, p_match uuid, p_sticker text) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me uuid := games_player(p_token);
  m matches%rowtype; s match_seats%rowtype;
begin
  if p_sticker is null or p_sticker not in ('gg', 'nice', 'oops', '!!', 'wow', 'fire') then
    raise exception 'no such sticker' using errcode = 'P0001', hint = 'match';
  end if;
  select * into m from matches where id = p_match for update;
  select * into s from match_seats where match_id = p_match and player_id = v_me;
  if m.id is null or s.seat is null then
    raise exception 'not your match' using errcode = 'P0001', hint = 'match';
  end if;
  if not (m.status = 'playing' or (m.status = 'over' and m.updated_at > now() - interval '30 seconds')) then
    raise exception 'this game is over' using errcode = 'P0001', hint = 'match';
  end if;
  if s.sticker_at > now() - interval '3 seconds' then
    raise exception 'easy on the stickers' using errcode = 'P0001', hint = 'match';
  end if;
  update match_seats set sticker = p_sticker, sticker_at = now() where match_id = p_match and seat = s.seat;
  update matches set version = version + 1 where id = p_match;
  return games_view(p_match, v_me);
end $$;

-- A challenge: the loser of a 2-player match asks the winner back to a room.
create table public.challenges (
  id           uuid primary key default gen_random_uuid(),
  game         text not null,
  room         uuid not null references public.matches (id) on delete cascade,
  from_player  uuid not null references public.players (id) on delete cascade,
  to_player    uuid not null references public.players (id) on delete cascade,
  created_at   timestamptz not null default now(),
  answer       text check (answer in ('yes', 'no'))
);
create index challenges_to on public.challenges (to_player, created_at);
alter table public.challenges enable row level security;
revoke all on public.challenges from anon, authenticated;

create function public.games_revenge(p_token text, p_match uuid) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me uuid := games_player(p_token);
  m matches%rowtype; s match_seats%rowtype; o match_seats%rowtype; v_room jsonb; v_old uuid;
begin
  select * into m from matches where id = p_match;
  select * into s from match_seats where match_id = p_match and player_id = v_me;
  if m.id is null or s.seat is null then
    raise exception 'not your match' using errcode = 'P0001', hint = 'match';
  end if;
  perform 1 from players where id = v_me for update;       -- two taps at once make one room
  select * into o from match_seats where match_id = p_match and seat <> s.seat;
  if m.status <> 'over' or m.seats <> 2 or m.winner is distinct from o.seat or o.bot or o.player_id is null then
    raise exception 'revenge is for a 2-player game you lost to a person' using errcode = 'P0001', hint = 'match';
  end if;
  select c.room into v_old from challenges c join matches r on r.id = c.room
   where c.from_player = v_me and c.to_player = o.player_id and c.game = m.game and c.answer is null
     and c.created_at > now() - interval '10 minutes' and r.status = 'waiting'
   order by c.created_at desc limit 1;
  if v_old is not null then
    return games_view(v_old, v_me);
  end if;
  v_room := games_create_room(p_token, m.game, 2, coalesce(m.mode, 'classic'));
  insert into challenges (game, room, from_player, to_player)
  values (m.game, (v_room->>'id')::uuid, v_me, o.player_id);
  return v_room;
end $$;

create function public.games_answer_challenge(p_token text, p_challenge uuid, p_yes boolean) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_me uuid := games_player(p_token);
  c challenges%rowtype; r matches%rowtype;
begin
  select * into c from challenges where id = p_challenge and to_player = v_me for update;
  select * into r from matches where id = c.room;
  if c.id is null or c.answer is not null or c.created_at <= now() - interval '10 minutes'
     or r.status is distinct from 'waiting' then
    raise exception 'that challenge is gone' using errcode = 'P0001', hint = 'match';
  end if;
  update challenges set answer = case when p_yes then 'yes' else 'no' end where id = c.id;
  if not p_yes then
    update matches set status = 'cancelled', version = version + 1, updated_at = now()
     where id = c.room and status = 'waiting';          -- the challenger's waiting room closes
    return '{}'::jsonb;
  end if;
  begin
    return games_join_room(p_token, c.game, r.code);
  exception when sqlstate 'P0001' then                  -- the room closed or filled meanwhile
    raise exception 'that challenge is gone' using errcode = 'P0001', hint = 'match';
  end;
end $$;

-- ── The match view: ranks, looks, stickers, XP, the crown and the record ─────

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
  public.games_create_room(text, text, integer, text),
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
