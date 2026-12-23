-- The Safecracker Duel online, and a shorter clock for the classic game
-- (docs/superpowers/specs/2026-12-23-safecracker-duel-design.md).
--
-- The rules are guess-the-number/safe/duel.py again, on the same state. Both
-- players move at the same time, so a duel's matches.turn is null. state.secret
-- holds what a player must not see: codes, moves locked in this turn, answers,
-- tricks and the truth behind faked hints. games_view gives each player their
-- own part of it as `mine`.
--
-- Classic Guess the Number: 20 seconds a guess instead of 45; running out skips
-- the turn, and three in a row is out.

alter table public.matches drop constraint if exists matches_mode_check;
alter table public.matches add constraint matches_mode_check check (
  mode is null
  or (game = 'tictactoe'
      and mode in ('mixed', 'classic', 'misere', 'gravity', 'vanishing', 'ultimate')
      and (mode <> 'ultimate' or seats = 2))
  or (game = 'dots'
      and mode in ('mixed', 'classic', 'gold', 'shapes', 'inked', 'misere', 'blitz', 'blueprints', 'blots',
                   'tools', 'teams')
      and (mode <> 'teams' or seats = 4))
  or (game = 'guess' and mode = 'duel' and seats = 2));

-- ── The rules ───────────────────────────────────────────────────────────────

-- Every code: four different digits, no 0 in front.
create function public.games_duel_codes() returns text[]
language sql immutable set search_path = public as $$
  select array_agg(n::text order by n) from generate_series(1000, 9999) n
   where substr(n::text, 1, 1) not in (substr(n::text, 2, 1), substr(n::text, 3, 1), substr(n::text, 4, 1))
     and substr(n::text, 2, 1) not in (substr(n::text, 3, 1), substr(n::text, 4, 1))
     and substr(n::text, 3, 1) <> substr(n::text, 4, 1)
$$;

create function public.games_duel_valid(p_code text) returns boolean
language sql immutable set search_path = public as $$
  select coalesce(p_code ~ '^[1-9][0-9]{3}$'
     and (select count(distinct x) = 4 from regexp_split_to_table(p_code, '') x), false)
$$;

-- A hint as one number: 10 for each gold, 1 for each silver.
create function public.games_duel_hint(p_code text, p_guess text) returns integer
language sql immutable as $$
  select 9 * ((substr(p_code, 1, 1) = substr(p_guess, 1, 1))::int + (substr(p_code, 2, 1) = substr(p_guess, 2, 1))::int
            + (substr(p_code, 3, 1) = substr(p_guess, 3, 1))::int + (substr(p_code, 4, 1) = substr(p_guess, 4, 1))::int)
       + (strpos(p_code, substr(p_guess, 1, 1)) > 0)::int + (strpos(p_code, substr(p_guess, 2, 1)) > 0)::int
       + (strpos(p_code, substr(p_guess, 3, 1)) > 0)::int + (strpos(p_code, substr(p_guess, 4, 1)) > 0)::int
$$;

create function public.games_duel_cards() returns text[]
language sql immutable as $$
  select array['sum', 'even', 'big', 'high', 'low', 'spread', 'first', 'last', 'parity', 'climb', 'outer']
$$;

create function public.games_duel_ask(p_card text, p_code text) returns text
language sql immutable set search_path = public as $$
  select case p_card
    when 'sum' then (a + b + c + d)::text
    when 'even' then ((a % 2 = 0)::int + (b % 2 = 0)::int + (c % 2 = 0)::int + (d % 2 = 0)::int)::text
    when 'big' then ((a >= 5)::int + (b >= 5)::int + (c >= 5)::int + (d >= 5)::int)::text
    when 'high' then greatest(a, b, c, d)::text
    when 'low' then least(a, b, c, d)::text
    when 'spread' then (greatest(a, b, c, d) - least(a, b, c, d))::text
    when 'first' then (a + b)::text
    when 'last' then (c + d)::text
    when 'parity' then translate((a % 2)::text || (b % 2)::text || (c % 2)::text || (d % 2)::text, '01', 'eo')
    when 'climb' then case when b > a then 'u' else 'd' end || case when c > b then 'u' else 'd' end
                      || case when d > c then 'u' else 'd' end
    when 'outer' then (a + d - b - c)::text end
  from (select substr(p_code, 1, 1)::int as a, substr(p_code, 2, 1)::int as b,
               substr(p_code, 3, 1)::int as c, substr(p_code, 4, 1)::int as d) x
$$;

-- What a player was told about the rival's code up to a turn, oldest first:
-- {"g": guess, "h": hint} or {"q": card, "a": answer}. p_true: the truth behind a faked hint.
create function public.games_duel_clues(p_state jsonb, p_seat integer, p_true boolean default false,
                                        p_turn integer default 99) returns jsonb
language sql immutable set search_path = public as $$
  select coalesce(jsonb_agg(
    case when t->>'k' = 'guess' then
           (select jsonb_build_object('g', t->'g', 'h', (h->>0)::int * 10 + (h->>1)::int)
              from (select coalesce(case when p_true then p_state->'secret'->'true'->p_seat::text->(i - 1)::text end,
                                    t->'h') as h) y)
         else jsonb_build_object('q', t->'q', 'a', p_state->'secret'->'answers'->p_seat::text->(i - 1)::text) end
    order by i), '[]'::jsonb)
  from jsonb_array_elements(p_state->'tries'->p_seat::text) with ordinality x(t, i)
  where t->>'k' <> 'miss' and (t->>'t')::int <= p_turn
$$;

-- The codes that agree with all of these clues.
create function public.games_duel_fitting(p_clues jsonb) returns text[]
language plpgsql immutable set search_path = public as $$
declare v_codes text[] := games_duel_codes(); q jsonb; v_word text; v_told text; v_hint integer;
begin
  for q in select * from jsonb_array_elements(p_clues) loop
    if q ? 'g' then
      v_word := q->>'g'; v_hint := (q->>'h')::integer;
      select coalesce(array_agg(c order by c), '{}') into v_codes
        from unnest(v_codes) c where games_duel_hint(c, v_word) = v_hint;
    else
      v_word := q->>'q'; v_told := q->>'a';
      select coalesce(array_agg(c order by c), '{}') into v_codes
        from unnest(v_codes) c where games_duel_ask(v_word, c) = v_told;
    end if;
  end loop;
  return v_codes;
end $$;

-- A wrong hint that fits everything shown so far, as close to the true one as can be; null if there is none.
create function public.games_duel_false_hint(p_code text, p_guess text, p_shown jsonb) returns integer
language sql immutable set search_path = public as $$
  select h from (select games_duel_hint(c, p_guess) as h, count(*) as n
                   from unnest(games_duel_fitting(p_shown)) c group by 1) x,
                (select games_duel_hint(p_code, p_guess) as t) y
   where h <> t and h <> 40
   order by abs(h / 10 - t / 10) + abs(h % 10 - t % 10), n desc, h limit 1
$$;

-- A fresh round: both hide a code.
create function public.games_duel_round(p_state jsonb) returns jsonb
language sql volatile set search_path = public as $$
  select p_state || jsonb_build_object(
    'round', coalesce((p_state->>'round')::integer, 0) + 1, 'phase', 'hide', 'turn', 0, 'locked', '[]'::jsonb,
    'cards', (select jsonb_agg(c) from (select c from unnest(games_duel_cards()) c order by random() limit 3) x),
    'left', '{"1": 7, "2": 7}'::jsonb, 'asks', '{"1": 0, "2": 0}'::jsonb, 'tries', '{"1": [], "2": []}'::jsonb,
    'liar', '{}'::jsonb, 'miss', '{"1": 0, "2": 0}'::jsonb,
    'secret', '{"codes": {}, "moves": {}, "answers": {"1": {}, "2": {}}, "tricks": {}, "true": {"1": {}, "2": {}}}'::jsonb)
$$;

create function public.games_duel_initial(p_best integer) returns jsonb
language sql volatile set search_path = public as $$
  select games_duel_round(jsonb_build_object(
    'mode', 'duel', 'best', p_best, 'need', p_best / 2 + 1, 'maxr', p_best + 2, 'wins', '{"1": 0, "2": 0}'::jsonb,
    'marks', '{"1": "red", "2": "blue"}'::jsonb, 'rounds', '[]'::jsonb, 'reveal', null))
$$;

create function public.games_duel_refuse(p_why text) returns void
language plpgsql immutable set search_path = public as $$
begin
  raise exception '%', p_why using errcode = 'P0001', hint = 'move';
end $$;

-- One player's action: {"hide": code}, {"liar": which try}, or this turn's move,
-- {"guess": code} or {"ask": card}, perhaps with "trick": "fake" or "move" and "code".
create function public.games_duel_act(p_state jsonb, p_seat integer, p_move jsonb) returns jsonb
language plpgsql immutable set search_path = public as $$
declare
  st jsonb := p_state; k text := p_seat::text; v_i integer; v_truth jsonb; v_trick text; v_move jsonb;
begin
  if jsonb_typeof(p_move) is distinct from 'object' then
    perform games_duel_refuse('that is not a move');
  end if;
  if p_move ? 'hide' then
    if st->>'phase' <> 'hide' or st->'locked' @> to_jsonb(p_seat) then
      perform games_duel_refuse('your code is set');
    end if;
    if not games_duel_valid(p_move->>'hide') then
      perform games_duel_refuse('four different digits, not starting with 0');
    end if;
    st := jsonb_set(st, array['secret', 'codes', k], to_jsonb(p_move->>'hide'));
    if jsonb_array_length(st->'locked') = 1 then
      return st || '{"phase": "play", "turn": 1, "locked": []}'::jsonb;
    end if;
    return jsonb_set(st, '{locked}', to_jsonb(array[p_seat]));
  end if;

  if st->>'phase' <> 'play' or st->'locked' @> to_jsonb(p_seat) or (st->'left'->>k)::integer <= 0 then
    perform games_duel_refuse('you are locked in');
  end if;

  if p_move ? 'liar' then
    if st->'liar' ? k then
      perform games_duel_refuse('one call a round');
    end if;
    v_i := case when p_move->>'liar' ~ '^[0-9]$' then (p_move->>'liar')::integer end;
    if v_i is null or (st->'tries'->k->v_i->>'k') is distinct from 'guess' then
      perform games_duel_refuse('pick one of your hints');
    end if;
    v_truth := st->'secret'->'true'->k->v_i::text;
    if v_truth is not null then
      st := jsonb_set(st, array['tries', k, v_i::text],
                      (st->'tries'->k->v_i) || jsonb_build_object('was', st->'tries'->k->v_i->'h', 'h', v_truth));
    else
      st := jsonb_set(st, array['left', k], to_jsonb((st->'left'->>k)::integer - 1));
    end if;
    return jsonb_set(st, array['liar', k], jsonb_build_object('i', v_i, 'right', v_truth is not null));
  end if;

  if p_move ? 'ask' then
    if (st->'asks'->>k)::integer >= 3 then
      perform games_duel_refuse('no questions left');
    end if;
    if jsonb_typeof(p_move->'ask') <> 'string' or not st->'cards' @> (p_move->'ask') then
      perform games_duel_refuse('that card is gone');
    end if;
    v_move := jsonb_build_object('ask', p_move->>'ask');
  else
    if not games_duel_valid(p_move->>'guess') then
      perform games_duel_refuse('four different digits, not starting with 0');
    end if;
    v_move := jsonb_build_object('guess', p_move->>'guess');
  end if;
  v_trick := p_move->>'trick';
  if v_trick is not null then
    if v_trick not in ('fake', 'move') then
      perform games_duel_refuse('no such trick');
    end if;
    if st->'secret'->'tricks' ? k then
      perform games_duel_refuse('one trick a round');
    end if;
    v_move := v_move || jsonb_build_object('trick', v_trick);
    if v_trick = 'move' then
      if not games_duel_valid(p_move->>'code') or p_move->>'code' = st->'secret'->'codes'->>k
         or not (p_move->>'code') = any (games_duel_fitting(games_duel_clues(st, 3 - p_seat))) then
        perform games_duel_refuse('that code does not fit what they know');
      end if;
      v_move := v_move || jsonb_build_object('code', p_move->>'code');
    end if;
  end if;
  st := jsonb_set(st, array['secret', 'moves', k], v_move);
  st := jsonb_set(st, array['miss', k], '0');
  return jsonb_set(st, '{locked}', case when jsonb_array_length(st->'locked') = 0 then to_jsonb(array[p_seat])
                                        else '[1, 2]'::jsonb end);
end $$;

-- Whether the turn can be settled: everyone with a move left has locked in.
create function public.games_duel_ready(p_state jsonb) returns boolean
language sql immutable set search_path = public as $$
  select p_state->>'phase' = 'play'
     and not exists (select 1 from generate_series(1, 2) k
                      where not p_state->'locked' @> to_jsonb(k) and (p_state->'left'->>k::text)::integer > 0)
$$;

-- The clock ran out: random codes, or lost moves. "out": the seats that missed three in a row.
create function public.games_duel_late(p_state jsonb) returns jsonb
language plpgsql volatile set search_path = public as $$
declare st jsonb := p_state; v_out integer[] := '{}'; v_codes text[]; v_n integer; k integer;
begin
  if st->>'phase' = 'hide' then
    v_codes := games_duel_codes();
    for k in 1 .. 2 loop
      if not st->'locked' @> to_jsonb(k) then
        st := jsonb_set(st, array['secret', 'codes', k::text],
                        to_jsonb(v_codes[1 + floor(random() * array_length(v_codes, 1))::integer]));
      end if;
    end loop;
    return jsonb_build_object('state', st || '{"phase": "play", "turn": 1, "locked": []}'::jsonb, 'out', '[]'::jsonb);
  end if;
  for k in 1 .. 2 loop
    if not st->'locked' @> to_jsonb(k) and (st->'left'->>k::text)::integer > 0 then
      v_n := (st->'miss'->>k::text)::integer + 1;
      st := jsonb_set(jsonb_set(st, array['miss', k::text], to_jsonb(v_n)),
                      array['secret', 'moves', k::text], '{"miss": true}');
      if v_n >= 3 then
        v_out := v_out || k;
      end if;
    end if;
  end loop;
  return jsonb_build_object('state', st || '{"locked": [1, 2]}'::jsonb, 'out', to_jsonb(v_out));
end $$;

-- Show both moves. The state after it, "round" (who won, 0 level) when the round
-- is over, and "match" with it when that was the last one.
create function public.games_duel_settle(p_state jsonb, p_seconds integer) returns jsonb
language plpgsql volatile set search_path = public as $$
declare
  st jsonb := p_state; s jsonb := p_state->'secret'; m jsonb; f jsonb; v_try jsonb;
  v_turn integer := (p_state->>'turn')::integer; v_cracked integer[] := '{}'; v_taken text[] := '{}';
  k integer; i integer; h integer; v_truth integer; v_code text; v_card text; v_new text;
  v_win integer; v_why text; v_left jsonb; a integer; b integer; v_back integer; v_match integer;
begin
  for k in 1 .. 2 loop                                     -- tricks first: a lock moves before a guess lands
    m := s->'moves'->k::text;
    if m->>'trick' = 'move' then
      s := jsonb_set(s, array['tricks', k::text],
                     jsonb_build_object('k', 'move', 't', v_turn, 'from', s->'codes'->k::text));
      s := jsonb_set(s, array['codes', k::text], m->'code');
    elsif m->>'trick' = 'fake' then
      s := jsonb_set(s, array['tricks', k::text], jsonb_build_object('k', 'fake', 't', v_turn, 'i', null));
    end if;
  end loop;
  for k in 1 .. 2 loop
    m := s->'moves'->k::text;
    continue when m is null;
    i := jsonb_array_length(st->'tries'->k::text);
    v_code := s->'codes'->>(3 - k)::text;
    st := jsonb_set(st, array['left', k::text], to_jsonb((st->'left'->>k::text)::integer - 1));
    if m ? 'miss' then
      v_try := jsonb_build_object('t', v_turn, 'k', 'miss');
    elsif m ? 'ask' then
      st := jsonb_set(st, array['asks', k::text], to_jsonb((st->'asks'->>k::text)::integer + 1));
      v_taken := v_taken || (m->>'ask');
      s := jsonb_set(s, array['answers', k::text, i::text], to_jsonb(games_duel_ask(m->>'ask', v_code)));
      v_try := jsonb_build_object('t', v_turn, 'k', 'ask', 'q', m->'ask');
    else
      v_truth := games_duel_hint(v_code, m->>'guess');
      h := v_truth;
      f := s->'tricks'->(3 - k)::text;
      if h = 40 then
        v_cracked := v_cracked || k;
      elsif f->>'k' = 'fake' and f->>'i' is null then
        h := games_duel_false_hint(v_code, m->>'guess', games_duel_clues(st || jsonb_build_object('secret', s), k));
        if h is not null then
          s := jsonb_set(s, array['true', k::text, i::text], jsonb_build_array(v_truth / 10, v_truth % 10));
          s := jsonb_set(s, array['tricks', (3 - k)::text, 'i'], to_jsonb(i));
        else                                               -- nobody would believe any: the trick is kept
          h := v_truth;
          s := s #- array['tricks', (3 - k)::text];
        end if;
      end if;
      v_try := jsonb_build_object('t', v_turn, 'k', 'guess', 'g', m->'guess', 'h', jsonb_build_array(h / 10, h % 10));
    end if;
    st := jsonb_set(st, array['tries', k::text], (st->'tries'->k::text) || jsonb_build_array(v_try));
  end loop;
  for v_card in select distinct x from unnest(v_taken) x loop
    select c into v_new from unnest(games_duel_cards()) c where not st->'cards' @> to_jsonb(c) order by random() limit 1;
    st := jsonb_set(st, '{cards}', (select jsonb_agg(case when c = v_card then v_new else c end order by n)
                                      from jsonb_array_elements_text(st->'cards') with ordinality x(c, n)));
  end loop;
  s := s || '{"moves": {}}'::jsonb;
  st := st || jsonb_build_object('locked', '[]'::jsonb, 'secret', s);
  if coalesce(array_length(v_cracked, 1), 0) = 0
     and ((st->'left'->>'1')::integer > 0 or (st->'left'->>'2')::integer > 0) then
    return jsonb_build_object('state', st || jsonb_build_object('turn', v_turn + 1));
  end if;

  -- the round is over
  if array_length(v_cracked, 1) = 1 then
    v_win := v_cracked[1]; v_why := 'crack';
  else
    if array_length(v_cracked, 1) = 2 then                 -- both, on the same turn: fewer questions
      a := (st->'asks'->>'1')::integer; b := (st->'asks'->>'2')::integer; v_why := 'asks';
    else                                                   -- nobody: fewer codes left
      a := cardinality(games_duel_fitting(games_duel_clues(st, 1, true)));
      b := cardinality(games_duel_fitting(games_duel_clues(st, 2, true)));
      v_left := jsonb_build_object('1', a, '2', b); v_why := 'left';
    end if;
    v_back := v_turn;
    while a = b and v_back > 1 loop                        -- level: who was closer a turn ago, or before that
      v_back := v_back - 1; v_why := 'closer';
      a := cardinality(games_duel_fitting(games_duel_clues(st, 1, true, v_back)));
      b := cardinality(games_duel_fitting(games_duel_clues(st, 2, true, v_back)));
    end loop;
    v_win := case when a = b then 0 when a < b then 1 else 2 end;
    if v_win = 0 then v_why := 'level'; end if;
  end if;
  if v_win > 0 then
    st := jsonb_set(st, array['wins', v_win::text], to_jsonb((st->'wins'->>v_win::text)::integer + 1));
  end if;
  st := st || jsonb_build_object(
    'reveal', jsonb_build_object('round', st->'round', 'winner', v_win, 'why', v_why, 'codes', s->'codes',
      'tricks', s->'tricks', 'true', s->'true', 'answers', s->'answers', 'tries', st->'tries', 'left', v_left,
      'liar', st->'liar'),
    'rounds', (st->'rounds') || jsonb_build_array(jsonb_build_object('w', v_win, 's', p_seconds,
      'mv', jsonb_build_object('1', jsonb_array_length(st->'tries'->'1'), '2', jsonb_array_length(st->'tries'->'2')),
      'asks', st->'asks')));
  a := (st->'wins'->>'1')::integer; b := (st->'wins'->>'2')::integer;
  if greatest(a, b) >= (st->>'need')::integer or (st->>'round')::integer >= (st->>'maxr')::integer then
    v_match := case when a = b then 0 when a > b then 1 else 2 end;
    return jsonb_build_object('state', st || '{"phase": "over"}'::jsonb, 'round', v_win, 'match', v_match);
  end if;
  return jsonb_build_object('state', games_duel_round(st), 'round', v_win);
end $$;

-- ── A duel as a match ───────────────────────────────────────────────────────

-- Write the state after an action or a timeout, settling the turn if it can be. The match row is locked.
create function public.games_duel_go(p_match uuid, p_state jsonb, p_out jsonb, p_at timestamptz) returns void
language plpgsql security definer set search_path = public as $$
declare
  m matches%rowtype; st jsonb := p_state; v_res jsonb; v_start timestamptz; v_seconds integer;
begin
  select * into m from matches where id = p_match for update;
  if not st->'secret' ? 't0' then                          -- when this round began, for its length
    st := jsonb_set(st, '{secret,t0}', to_jsonb(floor(extract(epoch from least(p_at, m.turn_started)))));
  end if;
  if games_duel_ready(st) then
    v_seconds := greatest(0, extract(epoch from p_at) - (st->'secret'->>'t0')::numeric)::integer;
    v_res := games_duel_settle(st, v_seconds);
    st := v_res->'state';
    v_start := p_at + case when v_res ? 'round' then interval '16 seconds' else interval '0' end;
    if v_res ? 'round' and not v_res ? 'match' then
      st := st || '{"ready": []}'::jsonb;
    end if;
  elsif st->>'phase' = 'play' and m.state->>'phase' = 'hide' then
    v_start := p_at;                                       -- both codes are hidden: the first turn
  end if;
  update matches set state = case when v_start is null or v_res ? 'round' then st else st - 'ready' end,
                     turn_started = coalesce(v_start, turn_started),
                     turn_deadline = case when v_start is null then turn_deadline
                                          else v_start + make_interval(secs => games_clock('guess', st)) end,
                     version = version + 1, updated_at = now()
   where id = p_match;
  if v_res ? 'match' then
    perform games_finish(p_match, (v_res->>'match')::smallint, 'normal');
  elsif jsonb_array_length(p_out) = 2 then
    update match_seats set out = 'timeout' where match_id = p_match;
    perform games_finish(p_match, 0::smallint, 'abandoned');
  elsif jsonb_array_length(p_out) = 1 then
    perform games_knock_out(p_match, (p_out->>0)::smallint, 'timeout', p_at);
  end if;
end $$;

-- Classic: out of time. The turn passes on; three in a row and you are out.
create function public.games_guess_skip(p_match uuid, p_seat smallint, p_at timestamptz) returns void
language plpgsql security definer set search_path = public as $$
declare m matches%rowtype; v_n integer;
begin
  select * into m from matches where id = p_match for update;
  v_n := coalesce((m.state->'miss'->>p_seat::text)::integer, 0) + 1;
  update matches set state = state - 'ready' || jsonb_build_object('miss',
                       coalesce(state->'miss', '{}'::jsonb) || jsonb_build_object(p_seat::text, v_n))
   where id = p_match;
  if v_n >= 3 then
    perform games_knock_out(p_match, p_seat, 'timeout', p_at);
    return;
  end if;
  update matches set turn = games_next_seat(p_match, p_seat), turn_started = p_at,
                     turn_deadline = p_at + make_interval(secs => games_turn_seconds(m.game)),
                     version = version + 1, updated_at = now()
   where id = p_match;
end $$;

-- ── The shared functions again, now knowing about duels ────────────────────

create or replace function public.games_turn_seconds(p_game text) returns integer
language sql immutable set search_path = public as $$
  select case p_game when 'guess' then 22 else 30 end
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
  if p_game = 'guess' and p_mode = 'duel' then
    if p_seats <> 2 then
      raise exception 'a duel is for 2 players' using errcode = 'P0001', hint = 'match';
    end if;
    return p_mode;
  end if;
  return null;
end $$;

create or replace function public.games_clock(p_game text, p_state jsonb) returns integer
language sql immutable set search_path = public as $$
  select case when p_game = 'tictactoe'
              then case when p_state->>'rmode' = 'ultimate' then 15 else 10 end + 2
              when p_game = 'dots'
              then case when p_state->>'phase' = 'blot' then 12 else coalesce((p_state->>'clock')::integer, 15) end + 2
              when p_state->>'mode' = 'duel'
              then case when p_state->>'phase' = 'hide' then 20 else 25 end + 2
              else games_turn_seconds(p_game) end
$$;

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
  elsif m.mode = 'duel' then
    st := games_duel_initial(coalesce(m.best, 3));
  else
    st := games_initial_state(m.game, m.seats);
  end if;
  update matches set
      status = 'playing', code = null, state = st,
      turn = case when m.mode = 'duel' then null else 1 end, turn_started = v_start,
      turn_deadline = v_start + make_interval(secs => games_clock(m.game, st)),
      version = version + 1, updated_at = now()
   where id = p_match;
end $$;

create or replace function public.games_create_room(p_token text, p_game text, p_seats integer default 2,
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
  if p_game = 'dots' or v_mode = 'duel' then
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
  if m.mode = 'duel' then                                  -- both move at the same time
    perform games_duel_go(p_match, games_duel_act(m.state, s.seat, p_move), '[]'::jsonb, now());
    return games_view(p_match, v_me);
  end if;
  if m.turn <> s.seat then
    raise exception 'not your turn' using errcode = 'P0001', hint = 'move';
  end if;
  v_out := games_apply(m.game, m.state, s.seat, p_move);
  update matches set state = v_out->'state', version = version + 1, updated_at = now() where id = p_match;
  perform games_after_move(p_match, s.seat, v_out, now());
  return games_view(p_match, v_me);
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
    if m.mode = 'duel' then
      exit when m.turn_deadline >= now();
      v_out := games_duel_late(m.state);
      perform games_duel_go(p_match, v_out->'state', v_out->'out', m.turn_deadline);
      continue;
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
      elsif m.game = 'guess' then
        perform games_guess_skip(p_match, m.turn, m.turn_deadline);
      else
        perform games_knock_out(p_match, m.turn, 'timeout', m.turn_deadline);
      end if;
    else
      exit;
    end if;
  end loop;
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
  if m.game = 'guess' and m.state ? 'miss' then               -- they are here again
    m.state := jsonb_set(m.state, array['miss', p_seat::text], '0');
    update matches set state = m.state where id = p_match;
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

-- `mine` in a duel: your code, your answers, your trick and the move you locked in.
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
                   'blot', m.state->'secret'->'blots'->v_seat::text)
                 when m.mode = 'duel' and m.status <> 'waiting' then jsonb_build_object(
                   'code', m.state->'secret'->'codes'->v_seat::text,
                   'answers', m.state->'secret'->'answers'->v_seat::text,
                   'trick', m.state->'secret'->'tricks'->v_seat::text,
                   'move', m.state->'secret'->'moves'->v_seat::text) end,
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
