-- Run before 0007 (then 0007, then 0007_ttt_modes_test.sql, all in one
-- transaction): a match in play and one waiting, the way the old server left them.
insert into matches (id, game, kind, seats, status, state, turn, turn_started, turn_deadline)
values ('00000000-0000-0000-0000-0000000000a7', 'tictactoe', 'quick', 2, 'playing',
        '{"n": 3, "board": "X........", "marks": {"1": "X", "2": "O"}, "last": 0, "line": null}',
        2, now(), now() + interval '30 seconds'),
       ('00000000-0000-0000-0000-0000000000a8', 'tictactoe', 'quick', 2, 'waiting', '{}', null, null, null);
insert into match_seats (match_id, seat, bot) values
  ('00000000-0000-0000-0000-0000000000a7', 1, true), ('00000000-0000-0000-0000-0000000000a7', 2, true);
