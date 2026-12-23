# Round card and match card: implementation plan

Spec: `docs/superpowers/specs/2026-12-23-round-card-design.md`. Branch `round-card`,
built inline, test first, one commit per task.

## Decisions the spec leaves open

- **Shared part** `engine/roundcard.py` holds state, timing, text layout and two
  record helpers; it never draws. `CardHost` is a small mixin the four `App` classes
  share: which buttons are live, and the 1 s guard on pressing them.
- `match.end` holds the card (or None). It is dropped when the next board is drawn.
- **Records** go in the save file's `options` as whole numbers. The first result is
  stored quietly; only beating a stored one gives a gold line.
- **Server**: between rounds `turn_started` is set 16 s ahead (15 s wait, 1 s start)
  and `state.ready` lists the seats that pressed. `games_ready` adds a seat; when
  every person still in is there, `turn_started` becomes one second from now and
  `ready` goes. The view gains `starts_ms`. A move, a skip or a leave cannot leave a
  match stuck, because the clock behind it always runs.
- **Stats online**: `state.tally` counts the running round (start, moves and slowest
  move per seat, Dots' scoring moves); each finished round is appended to
  `state.rounds`, which also gives the match card its marks and totals.
- **Old server** (0010 not applied): no `starts_ms`, so the card closes on "next
  round" or after 3 s, before the server's 4 s pause ends. Missing stats are left out.

## Tasks

1. `engine/roundcard.py` + `engine/tests/test_roundcard.py`.
2. Tic Tac Toe: cpu, two players, ultimate, Chalk School; then online rounds and match.
3. Dots & Boxes: cpu boards, notebook; then online.
4. Guess: classic vs computer, Vault; then online.
5. Snake: vs computer, practice, campaign; then the online match card.
6. `backend/0010_round_ready.sql` + rolled-back test; `backend/README.md`.
7. Render every card and look at it; all suites; PR.
