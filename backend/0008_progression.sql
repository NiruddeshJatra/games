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
  for s in select seat, player_id, out from match_seats
            where match_id = p_match and not bot and player_id is not null order by seat loop
    continue when s.out is not null;                    -- quitting never pays
    perform games_give_xp(p_match, s.seat, s.player_id,
                          case when s.seat = m.winner then 30 when m.winner = 0 then 15 else 10 end);
  end loop;
end $$;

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
