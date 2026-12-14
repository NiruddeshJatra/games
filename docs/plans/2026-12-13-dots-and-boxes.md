# Dots & Boxes (2-4 players) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild Dots & Boxes as a graph-paper notebook game for 2-4 players, against the computer and online, on the shared games backend.

**Architecture:** New package `dots/` in `E:\Projects\Connecting-Dots`, started by `main.py`, shaped like `tictactoe/` in `E:\Projects\Tic-Tac-Toe-Pygame` (logic / look / ui / game / online / net / textinput / store / sound). Server: migration `0005_dots.sql` adds the rules and a medium bot, and widens the move result with `again` and `done` flags.

**Tech Stack:** Python 3.13, pygame 2.6.1, pygbag 0.9.3 (venv `E:\Projects\web-games\.venv`), PL/pgSQL on Supabase project `ntcwsxuzstbplroxswsr`.

**Spec:** `E:\Projects\web-games\docs\2026-12-13-games-redesign-design.md` (sections "Update: 3-4 players and the new look" and "Update: the other three games").

## Global Constraints

- Canvas 600x800 portrait, letterboxed; same `main.py` for desktop and web.
- Board area `BOARD = Rect(75, 190, 450, 450)`; boxes per side `n = players + 2` (4, 5, 6).
- Inks in turn order: blue, red, green, purple. Paper off-white with faint blue grid and a red margin line; no brown/wood.
- Edge numbering (client and server identical): horizontal edge (row r 0..n, col c 0..n-1) = `r*n + c`; vertical edge (row r 0..n-1, col c 0..n) = `n*(n+1) + r*(n+1) + c`. Box (r, c) = `r*n + c`. Total edges `2*n*(n+1)`.
- Online: 30 s per move, quick match / room codes / start now / out rules / rematch / ratings exactly as Tic Tac Toe. Game id on the server: `dots`.
- Fonts: Patrick Hand and Caveat Brush (OFL), copied from the Tic Tac Toe repo with their licence files. Sounds synthesised in code.
- The old `Connecting Dots.py`, `README.md` edits and the untracked first-pass `game/` folder are the owner's: do not touch.
- No commits until the owner has seen the result; then commit on a branch.

## Review Focus

1. A move that completes two boxes at once: both boxes go to the mover, one extra turn only.
2. The last line of the board completes a box: the match ends at once; the winner is the in-player with most boxes, a tie for most is a draw (winner 0), and an out player with most boxes does not win.
3. A bot whose turn comes again after taking a box (server and client) keeps moving until it draws a line that completes nothing.
4. The out player's turn is skipped even when it is "again" for them (they timed out mid-streak).
5. Tapping on a phone: a tap near (within 18 px of) a free line picks it; a tap in the middle of a box picks nothing.

---

### Task 1: Server rules

**Files:**
- Create: `E:\Projects\web-games\backend\0005_dots.sql`
- Test: scratchpad `api_dots.py` (live API, `zz_test_` accounts, deleted at the end)

**Interfaces:**
- Produces: `games_initial_state('dots', seats)` = `{n, lines: '.'*E, boxes: '.'*n², marks: {"1":"blue","2":"red","3":"green","4":"purple"}, last: null}` where `lines`/`boxes` hold seat digits. `games_apply('dots', ...)` = `{state, result: null, again: bool, done: bool}`; TTT keeps `{state, result}` (again/done absent = false). Move payload `{"edge": int}`. `games_view` unchanged.
- Changes: `games_after_move(p_match, p_seat, p_out jsonb, p_at)` replaces the smallint version: result → finish; done → finish with winner = in-seat with most boxes (tie → 0); again and the seat still in → same seat, fresh clock; else next seat. `games_advance` asks `games_bot(game, state, seat, others[])` (TTT: existing `games_ttt_bot`; dots: `games_dots_bot`). `games_move` passes the whole result.

- [ ] **Step 1:** write `api_dots.py`: 2-player room, edges that complete one box keep the turn; an edge completing two boxes gives both; filling the board ends with the right winner and a tie as a draw; a 3-player room with start now (bot seat) where the bot takes an offered box and then moves again; an out player with most boxes loses; bad edge / taken edge refused with hint `move`; TTT 2-player game still works.
- [ ] **Step 2:** run it against the live server. Expected: fails ("game dots is not online yet").
- [ ] **Step 3:** write `0005_dots.sql`. Medium bot: take a box-completing edge; else a random edge that leaves no box with 3 sides; else the edge that makes the fewest 3-sided boxes. Lock order as in 0004 (match row first). Keep the 14 client grants; helpers revoked.
- [ ] **Step 4:** apply as migration `games_dots`; run `api_dots.py` and `api_seats.py`. Expected: both "ALL OK"; security advisors list the same 14 client functions.

### Task 2: Rules and bots in Python

**Files:** Create `dots/__init__.py`, `dots/logic.py`; Test `tests/test_logic.py`

**Interfaces:**
- Produces: `SIZES = {2: 4, 3: 5, 4: 6}`, `INKS = ("blue", "red", "green", "purple")`, `edge_count(n)`, `boxes_of(edge, n) -> list[int]` (1 or 2 boxes), `sides(box, n) -> list[int]` (4 edges), `apply(lines, boxes, edge, mark, n) -> int` (boxes completed by this edge; mutates the lists), `choose_edge(lines, boxes, n, level, rng=random) -> int`, `chains(lines, n) -> list[list[int]]` (groups of boxes that would be given away together), `LEVELS` (easy, medium, hard with blurbs).

- [ ] **Step 1:** tests: counts (n=4 → 40 edges), `boxes_of` for a corner/inner/edge line, `apply` taking 0/1/2 boxes, medium takes a free box, medium never offers a third side when a safe edge exists, hard gives away the shortest chain when no safe edge is left, every level returns a free edge on random boards (200 seeds).
- [ ] **Step 2:** run, expect failure (module missing). **Step 3:** implement. **Step 4:** `pytest -q` passes; pyflakes clean.

### Task 3: Notebook look and board geometry

**Files:** Create `dots/paper.py` (palette, fonts, `background()`, `pen_line()`, `hatch_box()`, `text()`, `icon()`), `dots/ui.py` (geometry, `Button`, `Screen`); Test `tests/test_ui.py`

**Interfaces:**
- Produces: `dot_pos(r, c, n)`, `edge_ends(edge, n) -> (p1, p2)`, `edge_at(pos, n, reach=18) -> int | None`, `box_rect(box, n)`, `INK = {"blue": ..., "red": ..., "green": ..., "purple": ...}`, `Button(label, center, action, size, sub=None, seed=1, on=False)` with the same behaviour as Tic Tac Toe's.

- [ ] **Step 1:** tests: `edge_at(midpoint of edge e) == e` for all edges at n=4,5,6; centre of a box → None; edge ends lie on dots; background pixels at the corners are paper-coloured, not brown; icon is 64x64.
- [ ] **Step 2-4:** fail, implement, pass.

### Task 4: Playing the computer

**Files:** Create `main.py`, `dots/game.py`, `dots/store.py`, `dots/sound.py`, copy `fonts/`; Test `tests/test_match.py`

**Interfaces:**
- Consumes: Tasks 2-3. Produces `Match(mode, level, players=2)` (`n`, `marks`, `lines`, `boxes`, `turn`, `score`, `round`, `name(mark)`), `App` with `go`, `start`, `place(edge)`, `update(dt)`, `draw()`, `next_round()`; `App.players`.

Screens as Tic Tac Toe: title (vs computer, play online, leaderboard, how to play, settings, credits), levels with the 2/3/4 players row, play, pause, round over. Header for 3-4 players: one chip per player with ink colour and box count. A completed box is hatched in the taker's ink with their initial; the extra-turn rule shown as "again!" under the board.

- [ ] **Step 1:** whole-round tests for 2, 3 and 4 players with easy bots (board fills, score sums to n², starter rotates); a box-completing move keeps the turn.
- [ ] **Step 2-4:** fail, implement, pass. Headless screenshots of 2-, 3- and 4-player games viewed.

### Task 5: Online

**Files:** Copy and adapt `net.py`, `textinput.py`, `online.py` from `tictactoe/`; Test `tests/test_online_view.py`, `tests/test_net.py`; scratchpad `dots_smoke3.py`, `web_dots3.py`

**Interfaces:** Consumes the Task 1 view (`state.lines`, `state.boxes`, `state.marks`, `state.last`). `GAME = "dots"`; moves send `{"edge": e}` with the 4 s timeout.

- [ ] **Step 1:** view tests with made-up views (names and inks for 3 seats, an out player cannot move, a box taken by another player is drawn when the view arrives, 2-player view works, poll/move timeouts).
- [ ] **Step 2-4:** fail, implement, pass.
- [ ] **Step 5:** 3 desktop clients against the live server (quick match of 3, play to the end, rematch, a timeout knock-out, a room of 4 with start now); a 3-player room with 2 browsers (600x800 and 390x760). Expected: all reach "over" with ratings shown; no page errors besides pygbag's "BrowserFS not found".

### Task 6: Build, check, tidy

- [ ] Add `"dots-and-boxes"` to `build.py` (`src = E:\Projects\Connecting-Dots`, leave out the old files); build web; view at 600x800 and 390x760; start the desktop game for 8 s.
- [ ] Delete `zz_test_%` players and their matches (keep the owner's accounts and matches).
- [ ] Self-review; report with screenshots, rulings and deferred minors; ask before committing.
