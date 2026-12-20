# Dots & Boxes modes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Board modes, a 15 s clock that draws a line for you, best-of series, endgame callouts, a stronger computer and 2v2 teams for Dots & Boxes, against the computer and online.

**Architecture:** A pure `dots/boards.py` owns modes, boards, points and endgame checks; `logic.py` gets the stronger computer. `game.py` runs local matches with those rules; `online.py` only draws what the server sends. Migration `backend/0009_dots_modes.sql` plays the same rules on the server; online the server is the only judge, so its board making need not match the client's, only the rules.

**Tech Stack:** Python 3 + pygame (pygbag for web), pytest; Supabase Postgres plpgsql.

**Spec:** `docs/superpowers/specs/2026-12-20-dots-modes-design.md`

## Global Constraints

- Clock 15 s a move (blitz 5, blot pick 12); server grace 2 s; 3 misses in a row = out (online).
- Point values: box 1, gold or highlighted 2, blotted 0, finished blueprint +3.
- Lines: `""` open, ink name drawn, `logic.BLOCK` cut, `logic.INKED` pre-drawn. Boxes: `""` open, ink name owned, `BLOCK` cut, `BLOT = "x"` blotted.
- Server strings: lines `.`/seat/`#`/`~`; boxes `.`/seat/`#`/`x`.
- Board of the week: `WEEKLY[((date - 1970-01-05).days // 7) % 7]`, `WEEKLY = (gold, shapes, inked, misere, blitz, blueprints, blots)`, UTC date, same on server.
- Tests: from `dots-and-boxes`, `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYTHONPATH="..;." /e/Projects/web-games/.venv/Scripts/python -m pytest -q tests`.
- Never apply 0009 live without the owner's yes; rolled-back transaction test only.

## Review Focus

- A cut box next to a live box must never count as finished when its one live side is drawn (client and server).
- A timed-out turn on a board with no safe lines must still draw a legal line, never crash or stall.
- Old Dots clients (no p_mode / p_best) still get classic best of 1 and a working match.
- A player knocked out mid-series: the series and early-finish math skip them.
- Eraser must not reopen a line of a taken or blotted box.

---

### Task 1: boards.py — modes, boards, points, endgame checks

**Files:** Create `dots-and-boxes/dots/boards.py`; Test `dots-and-boxes/tests/test_boards.py`

**Interfaces — Produces:**
- `ORDER`, `NAMES`, `HOW_TO[mode] -> (title, line1, line2)`, `WEEKLY`, `CLOCK=15`, `BLITZ=5`, `BLOT_CLOCK=12`, `GRACE=2`, `MISSES=3`, `BLOT="x"`, `SHAPES: dict[str, list[list[tuple[int,int]]]]` (I, O, T, S, L; all distinct rotations/mirrors).
- `week_mode(day: date) -> str`; `available(players: int, where: str) -> tuple[str, ...]` (`where` in quick/room/cpu).
- `make_board(mode, players, rng) -> dict(n, lines, boxes, gold: set, clock: int, misere: bool, shape: str|None)`.
- `value(board, box, hl) -> int`; `points(boxes, mark, gold, hl, done_cards) -> int`.
- `safe_count(lines, boxes, n) -> int`; `double_cross(lines, boxes, n) -> bool` (an open line whose two boxes are both open with 3 sides).
- `remaining(boxes, gold, hl, tools_left, cards_left) -> int`; `settled(scores: dict, remaining: int, misere: bool) -> bool`.
- `fits(boxes, n, mark, shape) -> bool`; `deal(rng, players) -> list[list[str]]` (2 different shapes each).

- [ ] Step 1: tests — week_mode(2026-12-21) equals `WEEKLY[(date(2026,12,21)-date(1970,1,5)).days//7 % 7]` and a Monday-to-Sunday week returns one mode; available(2,"quick") == ("classic", week); "teams" only in available(4,"room"); "tools" not in quick; make_board for each mode: gold count 4/4/6 by players and mirror pairs; shapes board n = players+3 and some BLOCK boxes, every line between two BLOCK boxes (or a BLOCK box and the edge) is BLOCK; inked has n//2+1 mirror pairs, no box with two INKED sides; misere flag; blitz clock 5; points with gold/hl/cards; safe_count on empty 2x2-player board == all lines; double_cross true on a hand-built domino; settled: {a:10,b:3} rem 6 → True, rem 7 → False; misère {a:2,b:9} rem 6 → True, rem 7 → False; fits finds an L in any rotation; deal gives 2 different shapes per player.
- [ ] Step 2: run, expect ImportError.
- [ ] Step 3: implement.
- [ ] Step 4: run, expect pass. Commit.

### Task 2: logic.py — stronger computer, auto line, misère

**Files:** Modify `dots-and-boxes/dots/logic.py`; Test `dots-and-boxes/tests/test_logic.py`

**Interfaces — Produces:** `handout(lines, boxes, n, edge) -> int` (boxes the next player can take in a row after `edge`); `auto_edge(lines, boxes, n, rng) -> int` (finish, else safe, else fewest handed out); `choose_edge(..., level, rng, misere=False)`; boxes with `BLOT`/`BLOCK` are never "finished".

- [ ] Step 1: tests — a cut box beside a live box is not finished by `apply` when the live side is drawn; hard leaves the last two of a chain (plays the far line of the domino) when a 3-chain is still to come; hard takes the whole chain when no long chain remains; hard opens the chain that hands out least; auto_edge never returns a drawn line and works with no safe lines; misère computer does not take a box when another line exists.
- [ ] Step 2: run, expect failures. Step 3: implement. Step 4: pass. Commit.

### Task 3: local match rules (vs computer)

**Files:** Modify `dots-and-boxes/dots/game.py`; Test `dots-and-boxes/tests/test_match.py`

**Interfaces — Consumes:** Task 1 and 2. **Produces:** `Match(mode, level, players=2, board="classic")` with `board, gold, hl, misere, clock, blots{mark:box}, cards{mark:[shape]}, done_cards{mark:[shape]}, tools{mark:{"eraser":bool,"highlight":bool}}, phase "blot"`; `App.use_tool(kind, target)`, `App.pick_blot(box)`; `self.data["options"]["cpu_board"]`.

- [ ] Step 1: tests — vs-computer move clock is 15 (5 on blitz) and at 0 an `auto_edge` line is drawn for you; gold box scores 2; misère: fewest points wins; ink blots: you pick a box first, closing a blotted box gives no point and ends the turn; blueprint finished gives +3 once; eraser rubs out an open-box line and is spent, refused on a taken box's line; highlighter doubles an open box; early finish ends the round with "can't be caught"; notebook pages keep their own clock.
- [ ] Step 2: fail. Step 3: implement. Step 4: pass. Commit.

### Task 4: local screens

**Files:** Modify `dots-and-boxes/dots/game.py`; Test `dots-and-boxes/tests/test_ui.py`

**Produces:** levels screen "board: <name>" button cycling `available(2,"cpu")`; how-to card first time per board and on the "?" at (40, 700); gold stars, highlight tint, grey blotted boxes, my blot mark, my blueprint cards (with a tick when done), eraser/highlighter buttons at (150, 752)/(450, 752); footer "safe lines: N", banners "no safe lines left", "double-cross!", "<name> can't be caught", "blot! no point".

- [ ] Step 1: tests — the board button cycles and saves; the card shows once; tool buttons only in tools mode on your turn; safe-line counter text; banners. Step 2: fail. Step 3: implement. Step 4: pass; render screenshots to the scratchpad and look. Commit.

### Task 5: server migration 0009

**Files:** Create `backend/0009_dots_modes.sql`, `backend/tests/0009_dots_modes_test.sql`; Modify `backend/README.md`

**Produces (client contract):** Dots state keys `mode, rmode, n, lines, boxes, gold[], hl[], clock, misere, teams, phase ("blot"|"play"), round, best, need, maxr, wins{}, pts{}, starter, miss{}, tools{seat:{eraser,highlight}}, cards_done{seat:[shape]}, prev, last, marks`; `secret {cards{seat:[...]}, blots{seat:box}}` hidden; view adds `mine {cards, blot}` for Dots. Moves: `{edge}`, `{blot}`, `{tool:"eraser",edge}`, `{tool:"highlight",box}`. `games_create_room(token, game, seats, mode, best)`; quick match refuses Dots modes other than classic and the week's. Timeouts draw a line (`auto`), 3 in a row = out. Teams: unrated, winner = lowest seat of the winning team.

- [ ] Step 1: write the test file (rolled back): mode check, constraint, old-signature call gives classic best 1, board shapes, cut-box never finished, gold scoring, blot hit, cards +3, eraser rules, highlight, early finish, misère winner, timeout auto line and knockout after 3, series to 2 wins in best of 3 with a 4 s pause, teams unrated, quick match week rule, view hides secret and shows mine, grants.
- [ ] Step 2: write the migration. Step 3: run migration + test in one execute_sql ending in a raise; expect `PASSED`. Commit.

### Task 6: online screens

**Files:** Modify `dots-and-boxes/dots/online.py`, `dots-and-boxes/dots/game.py`; Test `dots-and-boxes/tests/test_online_view.py`

**Produces:** lobby "board: <name>" (quick: classic / this week) and room "best of N"; `quick_match` / `invite` send p_mode (and p_best for rooms); `apply_view` reads the new state (boxes `x`, `#` lines, gold/hl, phase, mine, tools, cards_done, teams, series wins); skip note "time's up: a line was drawn for you (k of 3)"; header "round r · best of b · board"; end screen with series result and revealed cards/blots; tool buttons and blot picking send moves.

- [ ] Step 1: tests with fake views. Step 2: fail. Step 3: implement. Step 4: pass; renders. Commit.

### Task 7: how-to, docs, PR

- [ ] HOW_TO text (15 s, modes), README note 0009 pending; full suites (dots, root, ttt); push branch; open PR; triage Sourcery.
