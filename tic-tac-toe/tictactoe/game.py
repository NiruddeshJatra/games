"""Tic Tac Toe, chalk edition: the screens, the input and the match itself."""
import asyncio
import math
import random
from pathlib import Path

import pygame as pg

from engine.sound import Mixer

from . import chalk, logic, modes, school, store, ultimate
from .chalk import CHALK, DIM, H, PINK, SLATE, W, YELLOW
from .endcard import EndCardMixin
from .online import ONLINE_SCENES, OnlineMixin
from .ui import (BOARD, COLOR, OK_KEYS, WEB, Button, Dust, Ink, Screen, cell_at, cell_center, cell_size,
                 grid_lines, mark_strokes, star, tally_stroke)

LEVELS = [("easy", "Easy", "makes plenty of mistakes"),
          ("medium", "Medium", "blocks you, mostly"),
          ("hard", "Hard", "never loses")]
MULTI_ABOUT = {"easy": "makes plenty of mistakes", "medium": "takes wins, blocks",
               "hard": "blocks everyone, plans ahead"}
NUMBER_KEYS = {k: i for i, k in enumerate((pg.K_7, pg.K_8, pg.K_9, pg.K_4, pg.K_5, pg.K_6, pg.K_1, pg.K_2, pg.K_3))}
NUMBER_KEYS.update({k: i for i, k in enumerate((pg.K_KP7, pg.K_KP8, pg.K_KP9, pg.K_KP4, pg.K_KP5,
                                                pg.K_KP6, pg.K_KP1, pg.K_KP2, pg.K_KP3))})
HOW_TO = ["Take turns drawing your mark. Three in a row wins the round: across, down or corner to "
          "corner. A full board with no line is a draw. Two players use 3x3, three 4x4, four 5x5.",
          "Every move has a 10 second clock (15 in ultimate). Run out and your turn is skipped.",
          "Chalk School: twelve teachers, each with a new rule. Win two rounds to clear a level.",
          "Ultimate: nine small boards in one. Where you play sends the other player to that board. "
          "Claim three boards in a row to win.",
          "Play Online: 2 to 4 at a table, first to 3 round wins. Pick a mode, or mixed for a new one "
          "each round. Skip 3 turns in a row, or leave, and you are out.",
          "Tap a square, or use the arrows and Enter (on 3x3 also keys 1 to 9). Tap ? for the rules "
          "of what you are playing. Esc pauses."]
CREDITS = [("Tic Tac Toe, chalk edition", 34, CHALK, "title"),
           ("made by niruddeshjatra", 26, CHALK, "hand"),
           ("", 14, DIM, "hand"),
           ("fonts: Caveat Brush and Patrick Hand", 24, DIM, "hand"),
           ("(SIL Open Font License)", 22, DIM, "hand"),
           ("sounds: ElevenLabs, and Kenney (CC0)", 24, DIM, "hand"),
           ("", 14, DIM, "hand"),
           ("more games at niruddeshjatra.space/games", 24, YELLOW, "hand")]


BACK_LABELS = ("back", "main menu", "leave match")   # these sound like going back
SCHOOL_ORDER = [str(k + 1) for k in range(len(school.LEVELS))]   # school levels as the save file names them
HELP_SPOT = (40, 700)           # the "?" under the board that shows the how-to card again


# a tap that started the game reaches it in its first moment; one made during loading never does
START_TAP = 1.0


class Match:
    def __init__(self, mode, level, players=2):
        self.mode, self.level, self.players = mode, level, players   # mode: cpu, pvp, online, school, ultimate
        self.rules = school.LEVELS[level]["rules"] if mode == "school" else None
        self.n = 9 if mode == "ultimate" else self.rules["n"] if self.rules else logic.SIZES[players]
        self.won, self.forced = [""] * 9, None    # ultimate: each small board's state, and where you were sent
        self.scale = 3 / self.n                   # marks shrink on the bigger boards
        self.colors = dict(COLOR)                 # mark -> colour; online, a player's look can change theirs
        self.marks = logic.MARKS[:players]
        self.board = [""] * (self.n * self.n)
        self.starter = self.turn = "X"
        self.score = dict.fromkeys(self.marks, 0)
        self.score["draw"] = 0
        self.round = 1
        self.result = None                        # (winner or "draw", line) when the round ends
        self.phase = "intro"                      # intro, play, cpu, anim, ending, over, erase
        self.wait_until = self.erase_at = 0.0
        self.banner, self.hint = "", ""
        self.level_done, self.clock_left = False, 0.0     # school: someone has won two rounds; move clock
        self.order, self.moves, self.note = {}, 0, ""      # vanishing: each mark's squares, oldest first
        self.rmode = None                         # online: this round's mode, as the server says
        self.view = None                          # online: the latest match view from the server
        self.note_until = math.inf                # online: when a passing note (a skipped turn) goes away
        self.end = None                           # the round or match card, while one is up
        self.winners = []                         # who took each round so far
        self.tally, self.round_at, self.turn_at = {"mv": {}, "slow": {}}, None, 0.0   # this round, for the card

    @property
    def is_ultimate(self):
        return self.mode == "ultimate" or self.rmode == "ultimate"

    def how_to(self):
        """The how-to card for the rules being played."""
        if self.mode == "ultimate":
            return "ultimate"
        if self.rules:
            r = self.rules
            return ("vanishing" if r.get("vanish") else "gravity" if r["gravity"]
                    else "misere" if r["misere"] else "classic")
        return "classic"

    @property
    def vs_computer(self):
        return self.mode in ("cpu", "school") or (self.mode == "ultimate" and self.level != "pvp")

    def name(self, mark):
        if self.mode == "ultimate" and self.level == "pvp":
            return f"player {self.marks.index(mark) + 1}"
        if self.mode == "ultimate":
            return "you" if mark == "X" else "computer"
        if self.mode == "school":
            return "you" if mark == "X" else "teacher"
        if self.mode == "cpu":
            if mark == "X":
                return "you"
            return "computer" if self.players == 2 else f"computer {self.marks.index(mark)}"
        return f"player {self.marks.index(mark) + 1}"

    def next_mark(self, mark):
        return self.marks[(self.marks.index(mark) + 1) % self.players]

    def human_turn(self):
        return self.mode == "pvp" or (self.mode == "ultimate" and self.level == "pvp") or self.turn == "X"


# ---------------------------------------------------------------- the app

class App(OnlineMixin, EndCardMixin):
    def __init__(self):
        self.screen = Screen()
        self.canvas = pg.Surface((W, H))
        self.base = chalk.blackboard()
        self.layer = pg.Surface((W, H), pg.SRCALPHA)   # chalk drawn during a match
        self.data = store.load()
        self.sounds = Mixer.create(Path(__file__).parent / "sounds", self.data["volumes"], self.data["sound"])
        self.sounds.music_on = self.data["music"]
        self.rng = random.Random()
        self.ink, self.dust = Ink(), Dust()
        self.running, self.paused = True, False
        self.now, self.shake = 0.0, 0.0
        self.match = None
        self.hover_cell, self.cursor, self.keyboard = None, 4, False
        self.hovering = False
        self.eraser_at = None
        self.confirm_reset = False
        self.players = 2                                # 2, 3 or 4, chosen before a match
        self.over_buttons = []
        self.first_tap = START_TAP if WEB else 0.0
        self.card = None                                # the how-to card on screen, by mode
        self.init_online()
        self._make_art()
        self.go("menu")

    def _make_art(self):
        rng = random.Random(21)
        self.arrow = chalk.drawn([chalk.line((4, 20), (38, 20), 5, CHALK, rng),
                                  chalk.line((26, 8), (40, 20), 5, CHALK, rng),
                                  chalk.line((40, 20), (26, 32), 5, CHALK, rng)], (46, 40))
        self.pause_icon = chalk.drawn([chalk.arc((24, 24), 19, 19, -1.6, math.tau * 1.05, 4, DIM, rng),
                                       chalk.line((19, 15), (19, 33), 5, DIM, rng),
                                       chalk.line((29, 15), (29, 33), 5, DIM, rng)], (48, 48))
        self.menu_art = chalk.drawn([chalk.line((170, 178), (430, 174), 6, YELLOW, rng, wobble=3),
                                     chalk.line((60, 64), (96, 100), 8, CHALK, rng),
                                     chalk.line((96, 64), (60, 100), 8, CHALK, rng),
                                     chalk.arc((520, 86), 20, 19, -2, math.tau * 1.08, 7, YELLOW, rng)], (W, H))
        self.no_arrow = pg.Surface((1, 1), pg.SRCALPHA)     # the card's buttons have no room for one
        self.ghost = {}                           # faint marks under the pointer, made when first needed
        self.glyph = {mark: chalk.drawn(mark_strokes(mark, (20, 20), random.Random(8), 0.36), (40, 40))
                      for mark in logic.MARKS}
        self.eraser = chalk.eraser()
        self.dim = pg.Surface((W, H), pg.SRCALPHA)
        self.dim.fill((*SLATE, 225))

    # ---------------------------------------------------------- screens

    def go(self, scene):
        self.scene, self.focus, self.confirm_reset = scene, 0, False
        if self.fields:
            self.fields.close()
            self.fields = None
        self.message = ""
        if scene != "play":
            self.sounds.music("menu")
        back = Button("back", (300, 680), lambda: self.go("menu"), size=(200, 52), seed=9)
        if scene in ONLINE_SCENES:
            self.buttons = self.online_buttons(scene)
        elif scene == "menu":
            items = [("chalk school", lambda: self.go("school")),
                     ("play vs computer", lambda: self.go("levels")),
                     ("ultimate", lambda: self.go("ultimate")),
                     ("play online", self.open_online),
                     ("leaderboard", lambda: self.go("leaderboard")),
                     ("how to play", lambda: self.go("howto")),
                     ("settings", lambda: self.go("settings")),
                     ("credits", lambda: self.go("credits"))]
            self.buttons = [Button(label, (300, 250 + k * 54), action, size=(330, 44), seed=k + 1)
                            for k, (label, action) in enumerate(items)]
        elif scene == "ultimate":
            options = [("Easy", "easy", "grabs a small board when it can"),
                       ("Medium", "medium", "looks one move ahead"),
                       ("Hard", "hard", "looks three moves ahead"),
                       ("2 players", "pvp", "take turns on one device")]
            self.buttons = [Button(label, (300, 262 + k * 96), lambda lv=level: self.start("ultimate", lv, 2),
                                   size=(380, 80), sub=about, seed=k + 70)
                            for k, (label, level, about) in enumerate(options)]
            self.buttons.append(back)
        elif scene == "school":
            self.buttons = [Button(str(k + 1), (175 + (k % 2) * 250, 206 + (k // 2) * 76),
                                   lambda k=k: self.open_school(k), size=(230, 60),
                                   sub=level["name"], seed=60 + k) for k, level in enumerate(school.LEVELS)]
            self.buttons.append(back)
        elif scene == "levels":
            self.buttons = self.player_buttons(200, "levels")
            for k, (level, label, about) in enumerate(LEVELS):
                if self.players > 2:
                    about = MULTI_ABOUT[level]
                row = self.data["record"][level]
                if any(row.values()):
                    about += f"  ·  {row['win']}-{row['draw']}-{row['loss']}"
                self.buttons.append(Button(label, (300, 318 + k * 106), lambda lv=level: self.start("cpu", lv),
                                           size=(380, 86), sub=about, seed=k + 11))
            self.buttons.append(back)
        elif scene == "settings":
            self.buttons = [Button(self._sound_label(), (300, 260), self.toggle_sound, seed=31),
                            Button(self._music_label(), (300, 340), self.toggle_music, seed=33),
                            Button("reset my record", (300, 420), self.reset_record, seed=32), back]
        elif scene in ("howto", "credits"):
            self.buttons = [back]
        else:
            self.buttons = []

    def open_school(self, k):
        if store.unlocked(self.data, SCHOOL_ORDER, k):
            self.start("school", k)
        else:
            self.message = f"clear level {k} first"

    def player_buttons(self, y, scene):
        """The "2 / 3 / 4 players" choice: three small buttons in a row."""
        def pick(k):
            self.players = k
            self.go(scene)
            self.focus = k - 2
        return [Button(f"{k} players", (300 + (k - 3) * 140, y), lambda k=k: pick(k), size=(128, 46),
                       seed=150 + k, on=k == self.players) for k in (2, 3, 4)]

    def start(self, mode, level=None, players=None):
        self.match = Match(mode, level, players or self.players)
        self.cursor = len(self.match.board) // 2
        self.layer.fill((0, 0, 0, 0))
        self.ink.queue.clear()
        self.paused, self.eraser_at, self.confirm_leave = False, None, False
        if mode == "online":
            self.pause_buttons = [Button("resume", (300, 350), self.resume, seed=41),
                                  Button("leave match", (300, 430), self.leave_match, size=(420, 58), seed=44)]
        else:
            self.pause_buttons = [Button("resume", (300, 350), self.resume, seed=41),
                                  Button("restart level" if mode == "school" else "restart match", (300, 430),
                                         lambda: self.start(mode, level, players), seed=42),
                                  Button("main menu", (300, 510), self.quit_match, seed=43)]
        self.go("play")
        self.begin_round()
        if mode != "online":
            self.show_card(self.match.how_to(), first_time=True)

    def show_card(self, mode, first_time=False):
        """The how-to card for a mode. With first_time, only if this player has not seen it."""
        if first_time and self.data["options"].get(f"seen_{mode}"):
            return
        self.card = mode

    def close_card(self):
        if self.card:
            self.data["options"][f"seen_{self.card}"] = True
            store.save(self.data)
        self.card = None

    def quit_match(self):
        self.paused, self.match, self.eraser_at, self.watch = False, None, None, None
        self.ink.queue.clear()
        self.go("menu")

    def resume(self):
        self.paused, self.confirm_leave = False, False
        if self.match and self.match.mode == "online":
            self.pause_buttons[1].label = "leave match"

    def _sound_label(self):
        return f"sound: {'on' if self.data['sound'] else 'off'}"

    def toggle_sound(self):
        self.data["sound"] = self.sounds.enabled = not self.data["sound"]
        self.sounds.play("toggle")
        store.save(self.data)
        self.buttons[0].label = self._sound_label()

    def _music_label(self):
        return f"music: {'on' if self.data['music'] else 'off'}"

    def toggle_music(self):
        self.data["music"] = self.sounds.music_on = not self.data["music"]
        store.save(self.data)
        self.buttons[1].label = self._music_label()

    def reset_record(self):
        if not self.confirm_reset:
            self.confirm_reset = True
            self.buttons[2].label = "tap again to erase it"
            return
        sound, music = self.data["sound"], self.data["music"]
        self.data = store.defaults()
        self.data["sound"], self.data["music"] = sound, music
        store.save(self.data)
        self.confirm_reset = False
        self.buttons[2].label = "record erased"

    # ---------------------------------------------------------- a match

    def grid_strokes(self):
        """The board's lines as (start, end, width, color)."""
        m = self.match
        if m.is_ultimate:                          # thin lines inside the small boards, the big board's bold
            thin = [line for k, line in enumerate(grid_lines(9)) if (k % 8 + 1) % 3]
            return [(a, b, 3, DIM) for a, b in thin] + [(a, b, 8, CHALK) for a, b in grid_lines(3)]
        return [(a, b, 7 if m.n == 3 else 6, CHALK) for a, b in grid_lines(m.n)]

    def begin_round(self, fast=False):
        m = self.match
        if m.mode == "online" and m.view:
            self.online_round_rules(m.view["state"])
        m.board = school.empty(m.rules) if m.rules else [""] * (m.n * m.n)
        m.won, m.forced = [""] * 9, None
        m.order, m.moves, m.note = {}, 0, ""
        m.turn, m.result, m.phase = m.starter, None, "intro"
        m.end, m.tally, m.round_at = None, {"mv": {}, "slow": {}}, None
        self.sounds.music("play")
        speed, delay = (0.12, 0.1) if fast else (0.2, 0.25)
        speed *= 3 / min(m.n, 5)
        lines = self.grid_strokes()
        if m.is_ultimate:
            speed = 0.05 if fast else 0.08
        for k, (a, b, width, color) in enumerate(lines):
            jitter = [(x + self.rng.uniform(-4, 4), y + self.rng.uniform(-4, 4)) for x, y in (a, b)]
            self.ink.add(chalk.line(*jitter, width, color, self.rng),
                         self.now + delay + k * speed * 0.8, speed)
        half = cell_size(m.n) // 2 - 14
        for k, i in enumerate(m.rules["blocked"] if m.rules else ()):   # a hatched square: out of play
            x, y = cell_center(i, m.n)
            for d in (-half, 0, half):
                self.ink.add(chalk.line((x + d - half // 2, y + half), (x + d + half // 2, y - half), 4, DIM,
                                        self.rng), self.now + delay + (len(lines) + k) * speed * 0.8, speed / 2)
        self.sounds.play("chalk")
        if m.mode == "online" and m.view:
            self.show_card(self.online_card_mode(first=True), first_time=True)

    def next_turn(self):
        m = self.match
        m.turn_at = self.now
        if m.round_at is None:
            m.round_at = self.now
        if m.mode == "online":
            m.phase = "live"
        elif m.human_turn():
            m.phase = "play"
            m.clock_left = float(modes.clock(m.mode, m.rules["clock"] if m.rules else 0))
        else:
            m.phase, m.wait_until = "cpu", self.now + self.rng.uniform(0.45, 0.85)

    def place(self, i):
        m = self.match
        if m.mode == "online":
            self.place_online(i)
            return
        self.log_move()
        gone = school.place(m.board, m.rules, m.order, i, m.turn) if m.rules else None
        m.board[i], m.moves, m.note = m.turn, m.moves + 1, ""
        if gone is not None:
            self.wipe_cell(gone)
        strokes = mark_strokes(m.turn, cell_center(i, m.n), self.rng, m.scale, m.colors[m.turn])
        for k, stroke in enumerate(strokes):
            self.ink.add(stroke, self.now + k * 0.15, 0.26 if m.turn == "O" else 0.13)
        if m.mode == "ultimate":
            b = ultimate.sub(i)
            m.forced = ultimate.play(m.board, m.won, i, m.turn)
            if m.won[b] in ("X", "O"):             # a big mark over the small board it claims
                for k, stroke in enumerate(mark_strokes(m.turn, cell_center(b, 3), self.rng, 0.95, m.colors[m.turn])):
                    self.ink.add(stroke, self.now + 0.3 + k * 0.15, 0.26 if m.turn == "O" else 0.13)
        self.sounds.play("chalk")
        m.phase = "anim"

    def wipe_cell(self, i):
        """Rub one mark off the board (vanishing), leaving the grid lines."""
        m = self.match
        cs = cell_size(m.n)
        r = pg.Rect(0, 0, cs - 20, cs - 20)
        r.center = cell_center(i, m.n)
        self.layer.fill((0, 0, 0, 0), r)
        self.dust.emit(r.center, 0.9)
        self.sounds.play("erase")

    def skip_turn(self):
        """The clock ran out: the turn passes on (in ultimate the next player may go anywhere)."""
        m = self.match
        m.note = "time's up: turn skipped" if m.vs_computer else f"time's up: {m.name(m.turn)} skipped"
        m.tally["slow"][m.turn] = self.now - m.turn_at
        m.forced = None
        m.turn = m.next_mark(m.turn)
        self.sounds.play("back")
        self.next_turn()

    def after_place(self):
        m = self.match
        if m.mode == "ultimate":
            done = ultimate.result(m.won)
            if done and done[0] == "draw":
                m.result = done
                self.finish_round()
            elif done:
                self.strike(done[1], done[0], 3)
                m.result, m.phase = done, "ending"
            else:
                m.turn = m.next_mark(m.turn)
                self.next_turn()
            return
        if m.rules:
            done = school.result(m.board, m.rules, m.moves)
            won = done if done and done[0] != "draw" else None
            if done and not won:
                m.result = done
                self.finish_round()
                return
        else:
            won = logic.winner(m.board, m.n)
        if won:
            self.strike(won[1], won[0])
            self.sounds.play("chalk")
            m.result, m.phase = won, "ending"
        elif all(m.board):
            m.result = ("draw", None)
            self.finish_round()
        else:
            m.turn = m.next_mark(m.turn)
            self.next_turn()

    def strike(self, line, mark, n=None, color=None):
        """The line through a winning row: pink, or white when pink (the triangle) won."""
        n = n or self.match.n
        (x1, y1), (x2, y2) = cell_center(line[0], n), cell_center(line[-1], n)
        ex, ey = (x2 - x1) * 0.25, (y2 - y1) * 0.25
        color = color or (CHALK if mark == "T" else PINK)
        self.ink.add(chalk.line((x1 - ex, y1 - ey), (x2 + ex, y2 + ey), 9, color,
                                self.rng, wobble=2.5), self.now + 0.05, 0.28)
        self.sounds.play("chalk")

    def finish_round(self):
        m = self.match
        who = m.result[0]
        m.score[who] += 1
        m.phase, m.hint = "over", ""
        m.winners.append(None if who == "draw" else who)
        if who == "draw":
            m.banner = "it's a draw"
            self.sounds.play("draw")
        else:
            m.banner = "you win!" if m.vs_computer and who == "X" else f"{m.name(who)} wins!"
            self.sounds.play("lose" if m.vs_computer and who != "X" else "win")
            self.shake = 0.25
            k = m.score[who] - 1
            if k < 15 and m.players == 2:
                self.ink.add(tally_stroke("L" if who == "X" else "R", k, m.colors[who], self.rng), self.now + 0.2, 0.09)
        if m.mode == "school":
            self.school_round_over()
        if m.mode == "cpu":
            outcome = "win" if who == "X" else "draw" if who == "draw" else "loss"
            if store.record(self.data, m.level, outcome) and self.data["streak"] >= 2:
                m.hint = f"new best: {self.data['streak']} wins in a row!"
            store.save(self.data)
        self.show_round_card()

    def show_round_card(self):
        m = self.match
        who = m.result[0]
        winner = None if who == "draw" else who
        me = "X" if m.vs_computer else None
        tone = "draw" if not winner else "lose" if me and winner != me else "win"
        took = self.now - (self.now if m.round_at is None else m.round_at)
        gold = self.fastest_win(took) if me and winner == me else ""
        stats = self.card_stats([{**m.tally, "s": took}], me, winner)
        if m.level_done:
            label = "try again" if m.stars is None else "next level" if m.level + 1 < len(school.LEVELS) else "done"
            self.make_card(m.banner, "win" if m.stars else "lose", [(label, self.next_round)], stars=m.stars,
                           score=None if m.stars else [m.score["X"], m.score["O"]], gold=gold, stats=stats,
                           lines=[m.hint] if m.hint else [])
            self.sounds.music("win" if m.stars else "lose")
            return
        lines = [m.hint] if m.mode == "school" else []
        self.make_card(m.banner, tone, [("next round", self.next_round)], score=[m.score[k] for k in m.marks],
                       gained=m.marks.index(winner) if winner else None, stats=stats, lines=lines,
                       gold=gold or ("" if lines else m.hint))

    def school_round_over(self):
        """First to two round wins takes the level; clearing it earns stars and opens the next."""
        m = self.match
        if m.score["X"] < 2 and m.score["O"] < 2:
            m.hint = "first to 2 clears the level"
            return
        m.level_done, m.stars = True, None
        if m.score["O"] >= 2:
            m.banner = "the teacher wins"
            return
        stars = school.stars(m.score["X"], m.score["O"], m.score["draw"])
        m.stars = stars
        better = store.award(self.data, SCHOOL_ORDER[m.level], stars)
        store.save(self.data)
        m.banner = "level cleared!"
        last = m.level + 1 == len(school.LEVELS)
        m.hint = "you passed chalk school!" if last else "a new best" if better else ""
        self.shake = 0.4

    def next_round(self):
        m = self.match
        if m.level_done:
            if m.score["X"] < 2:
                self.start("school", m.level)
            elif m.level + 1 < len(school.LEVELS):
                self.start("school", m.level + 1)
            else:
                self.quit_match()
                self.go("school")
            return
        m.starter = m.next_mark(m.starter)
        m.round += 1
        m.phase, m.erase_at, m.end = "erase", self.now, None
        self.sounds.play("erase")

    def update_erase(self):
        """The eraser wipes the board in three passes, then a new round starts."""
        m = self.match
        p = (self.now - m.erase_at) / 0.6
        self.eraser_at = None
        for k in range(3):
            pb = max(0.0, min(1.0, p * 3 - k))
            if pb <= 0:
                continue
            band = pg.Rect(BOARD.left - 30, BOARD.top - 30 + k * 170, BOARD.width + 60, 170)
            reach = int(band.width * pb)
            if k % 2 == 0:
                self.layer.fill((0, 0, 0, 0), (band.left, band.top, reach, band.height))
                front = band.left + reach
            else:
                self.layer.fill((0, 0, 0, 0), (band.right - reach, band.top, reach, band.height))
                front = band.right - reach
            if pb < 1:
                self.eraser_at = (front, band.centery)
                self.dust.emit((front, band.centery + 20), 0.9)
        if p >= 1 and not (m.mode == "online" and m.view is None):   # online: wait for the new match
            self.begin_round(fast=True)

    def press(self, button):
        if button.action == self.toggle_sound:
            pass                                 # toggle_sound plays its own, once sound is on
        elif button.label in BACK_LABELS:
            self.sounds.play("back")
        else:
            self.sounds.play("click")
        button.action()

    def update(self, dt):
        self.first_tap = max(0.0, self.first_tap - dt)
        self.sounds.update(dt)
        self.dust.update(dt)
        self.shake = max(0.0, self.shake - dt)
        self.update_online(dt)
        m = self.match
        online = self.scene == "play" and m is not None and m.mode == "online"
        if self.scene != "play" or m is None or (self.paused and not online):
            return
        if self.card and not online:          # the game waits while its how-to card is up
            return
        self.now += dt                       # an online match goes on while paused: the clock is real
        self.ink.update(self.layer, self.now, self.dust)
        if m.end:
            m.end.update(dt)
        if online and m.phase != "intro" and m.phase != "erase":
            self.update_online_match()
        elif m.phase == "intro" and not self.ink.busy():
            self.next_turn()
        elif m.phase == "anim" and not self.ink.busy():
            self.after_place()
        elif m.phase == "ending" and not self.ink.busy():
            self.finish_round()
        elif m.phase == "play" and m.clock_left:
            m.clock_left = max(0.0, m.clock_left - dt)
            if not m.clock_left:                           # out of time: the turn is skipped
                self.skip_turn()
        elif m.phase == "cpu" and self.now >= m.wait_until and m.mode == "ultimate":
            self.place(ultimate.choose(m.board, m.won, m.forced, m.turn, m.level, self.rng))
        elif m.phase == "cpu" and self.now >= m.wait_until and m.rules:
            level = school.LEVELS[m.level]
            self.place(school.teacher_move(m.board, m.rules, m.turn, level["teacher"], self.rng, level.get("slip"),
                                           m.order, m.moves))
        elif m.phase == "cpu" and self.now >= m.wait_until:
            self.place(logic.choose_move(m.board, m.turn, m.level, self.rng, m.players))
        elif m.phase == "erase":
            self.update_erase()

    # ---------------------------------------------------------- input

    def active_buttons(self):
        if self.scene == "play":
            if self.paused:
                return self.pause_buttons
            return self.card_buttons()
        return self.buttons

    def handle(self, event):
        if self.first_tap and event.type == pg.MOUSEBUTTONDOWN:
            self.first_tap = 0.0       # the browser's "click or tap to start" tap is not meant for the menu
            return
        if event.type == pg.QUIT and not WEB:
            self.running = False
        elif self.fields and self.fields.focused() and event.type in (pg.KEYDOWN, pg.TEXTINPUT):
            action = self.fields.handle(event)    # typing into a box (the browser reads its own boxes)
            if action:
                self.field_action(action)
        elif event.type == pg.MOUSEMOTION:
            self.pointer(self.screen.to_canvas(event.pos))
        elif event.type == pg.MOUSEBUTTONDOWN and event.button == 1:
            self.click(self.screen.to_canvas(event.pos))
        elif event.type == pg.KEYDOWN:
            self.key(event.key)

    def pointer(self, pos):
        for k, button in enumerate(self.active_buttons()):
            if button.rect.collidepoint(pos):
                if k != self.focus or not self.hovering:
                    self.sounds.play("hover")
                self.focus, self.hovering = k, True
                break
        else:
            self.hovering = False
        if self.scene == "play" and self.match:
            self.hover_cell, self.keyboard = cell_at(pos, self.match.n), False

    def click(self, pos):
        if self.fields and not WEB and self.fields.click(pos):
            return
        if self.fields and not WEB:
            self.fields.focus = None
        if self.card and self.scene == "play":
            self.close_card()
            return
        for button in self.active_buttons():
            if button.rect.collidepoint(pos):
                if not self.card_blocks():
                    self.press(button)
                return
        if self.scene != "play" or self.paused:
            return
        m = self.match
        if math.dist(pos, HELP_SPOT) < 26 and not m.end:
            self.show_card(self.card_mode())
        elif math.dist(pos, (300, 50)) < 28:
            self.paused, self.focus = True, 0
        elif m.mode == "online" and m.phase in ("play", "live", "anim") and self.sticker_key(pos):
            self.send_sticker(self.sticker_key(pos))
        elif m.phase == "play":
            i = self.target(cell_at(pos, m.n))
            if i is not None:
                self.place(i)

    def key(self, key):
        buttons = self.active_buttons()
        if buttons:
            if key in (pg.K_UP, pg.K_LEFT):
                self.focus = (self.focus - 1) % len(buttons)
                self.sounds.play("hover")
            elif key in (pg.K_DOWN, pg.K_RIGHT, pg.K_TAB):
                self.focus = (self.focus + 1) % len(buttons)
                self.sounds.play("hover")
            elif key in OK_KEYS and self.card_blocks():
                pass
            elif key in OK_KEYS:
                self.press(buttons[min(self.focus, len(buttons) - 1)])
            elif key == pg.K_ESCAPE:
                if self.paused:
                    self.resume()
                elif self.scene == "play":
                    self.paused, self.focus = True, 0
                elif self.scene in ("join", "profile", "waiting"):
                    self.cancel_wait() if self.scene == "waiting" else self.go("lobby")
                elif self.scene != "menu":
                    self.go("menu")
            return
        if self.scene != "play":
            return
        m = self.match
        if self.card:
            if key in OK_KEYS or key == pg.K_ESCAPE:
                self.close_card()
            return
        if key == pg.K_SLASH:                              # "?" on most keyboards
            self.show_card(self.card_mode())
        elif key in (pg.K_ESCAPE, pg.K_p):
            self.paused, self.focus = True, 0
        elif m.phase == "play":
            moves = {pg.K_LEFT: (-1, 0), pg.K_RIGHT: (1, 0), pg.K_UP: (0, -1), pg.K_DOWN: (0, 1)}
            if key in moves:
                dx, dy, n = *moves[key], m.n
                self.cursor = (self.cursor // n + dy) % n * n + (self.cursor % n + dx) % n
                self.keyboard = True
            elif key in OK_KEYS and self.target(self.cursor) is not None:
                self.place(self.target(self.cursor))
            elif m.n == 3 and key in NUMBER_KEYS and self.target(NUMBER_KEYS[key]) is not None:
                self.cursor = NUMBER_KEYS[key]
                self.place(self.target(self.cursor))

    def card_mode(self):
        return self.online_card_mode() if self.match.mode == "online" else self.match.how_to()

    def target(self, i):
        """The square a tap on square i fills, or None: taken, out of play, or (with gravity)
        a full column. With gravity the mark falls to the bottom of i's column."""
        m = self.match
        if i is None:
            return None
        if m.rules:
            return school.drop(m.board, m.rules, i)
        if m.is_ultimate:
            return i if i in ultimate.legal(m.board, m.won, m.forced) else None
        return None if m.board[i] else i

    # ---------------------------------------------------------- drawing

    def blit_text(self, words, size, center, color=CHALK, kind="hand"):
        surf = chalk.text(words, size, color, kind)
        self.canvas.blit(surf, surf.get_rect(center=center))

    def draw(self):
        c = self.canvas
        c.blit(self.base, (0, 0))
        if self.scene == "play":
            self.draw_match()
        elif self.scene in ONLINE_SCENES:
            self.draw_online_page()
        else:
            self.draw_page()
        for k, button in enumerate(self.active_buttons()):
            button.draw(c, k == self.focus, self.no_arrow if self.end_card() else self.arrow)
        self.veil_buttons()
        self.dust.draw(c)
        shake = (0, 0)
        if self.shake:
            shake = (self.rng.uniform(-4, 4), self.rng.uniform(-4, 4))
        self.screen.present(c, shake)

    def draw_page(self):
        scene = self.scene
        if scene == "menu":
            self.canvas.blit(self.menu_art, (0, 0))
            self.blit_text("Tic Tac Toe", 96, (300, 118), kind="title")
            self.blit_text("a chalkboard classic", 28, (300, 208), DIM)
            self.blit_text(self._record_line(), 22, (300, 706), DIM)
        elif scene == "school":
            self.blit_text("chalk school", 60, (300, 82), kind="title")
            total = sum(self.data["stars"].get(k, 0) for k in SCHOOL_ORDER)
            self.blit_text(self.message or f"{total} of {3 * len(SCHOOL_ORDER)} stars", 24, (300, 142),
                           PINK if self.message else DIM)
            self.draw_school_marks()
        elif scene == "ultimate":
            self.blit_text("ultimate", 64, (300, 100), kind="title")
            self.blit_text("nine boards in one", 26, (300, 170), DIM)
        elif scene == "levels":
            self.blit_text("pick your opponent", 56, (300, 110), kind="title")
            words = ("you draw X and the computer draws O" if self.players == 2
                     else f"you draw X; {self.players - 1} computers play the rest")
            self.blit_text(words, 24, (300, 252), DIM)
        elif scene == "settings":
            self.blit_text("settings", 64, (300, 130), kind="title")
            best = self.data["best_streak"]
            if best:
                self.blit_text(f"best win streak vs computer: {best}", 24, (300, 500), DIM)
        elif scene == "howto":
            self.blit_text("how to play", 64, (300, 110), kind="title")
            for line, y, size in self.howto_lines():
                self.blit_text(line, size, (300, y))
        elif scene == "credits":
            self.blit_text("credits", 64, (300, 110), kind="title")
            y = 200
            for words, size, color, kind in CREDITS:
                if words:
                    self.blit_text(words, size, (300, y), color, kind)
                y += size + 18

    def draw_school_marks(self):
        """Each level's best stars in its corner, or a padlock while it is closed."""
        c = self.canvas
        for k, button in enumerate(self.buttons[:len(SCHOOL_ORDER)]):
            r = button.rect
            if not store.unlocked(self.data, SCHOOL_ORDER, k):
                body = pg.Rect(r.right - 30, r.top + 14, 18, 14)
                pg.draw.arc(c, DIM, (body.left + 3, body.top - 9, 12, 16), 0, math.pi, 2)
                pg.draw.rect(c, DIM, body)
                continue
            got = self.data["stars"].get(SCHOOL_ORDER[k], 0)
            for i in range(3):
                star(c, (r.right - 20 - (2 - i) * 18, r.top + 16), 7, YELLOW if i < got else DIM, i < got)

    def howto_lines(self):
        """The how-to text as (line, y, size), at the largest size that ends above the back button."""
        for size in range(27, 17, -1):
            y, out = 180, []
            for para in HOW_TO:
                for line in chalk.wrap(para, size, 500):
                    out.append((line, y, size))
                    y += size + 5
                y += size // 2
            if y - size // 2 < 640:
                return out
        return out

    def _record_line(self):
        totals = {o: sum(row[o] for row in self.data["record"].values()) for o in store.OUTCOMES}
        if not any(totals.values()):
            return "no games yet. the board is waiting."
        return (f"vs computer: {totals['win']} won · {totals['draw']} drawn · {totals['loss']} lost"
                f" · best streak {self.data['best_streak']}")

    def draw_match(self):
        c, m = self.canvas, self.match
        if m.mode == "online":
            self.draw_online_header()
        else:
            self.draw_header()
        if m.is_ultimate and m.phase in ("play", "cpu"):   # the small boards you may play in
            boards = {ultimate.sub(i) for i in ultimate.legal(m.board, m.won, m.forced)}
            size = cell_size(3)
            for b in boards:
                x, y = cell_center(b, 3)
                glow = pg.Surface((size - 10, size - 10), pg.SRCALPHA)
                glow.fill((*m.colors[m.turn], 26))
                c.blit(glow, (x - size // 2 + 5, y - size // 2 + 5))
        c.blit(self.layer, (0, 0))
        self.draw_fading(m.rules, m.order)
        self.draw_cursor()
        if self.eraser_at:
            x, y = self.eraser_at
            c.blit(self.eraser, (x - 50, y - 20))
        if m.mode == "online":
            self.draw_online_footer()
        else:
            self.draw_footer()
        if m.phase not in ("over", "roundover") and not self.paused:
            pg.draw.circle(c, DIM, HELP_SPOT, 19, 2)
            self.blit_text("?", 28, (HELP_SPOT[0] + 1, HELP_SPOT[1] - 1), DIM, "title")
        self.draw_end_card()
        if self.card:
            self.draw_card()
        if self.paused:
            c.blit(self.dim, (0, 0))
            self.blit_text("paused", 72, (300, 230), kind="title")
            if m.mode == "online":
                self.blit_text("the clock keeps running", 26, (300, 290), DIM)

    def draw_fading(self, rules, order):
        """Vanishing: the mark the player to move will lose next flickers."""
        m = self.match
        if not rules or not rules.get("vanish") or m.phase not in ("play", "cpu", "live"):
            return
        cell = school.oldest(order, rules, m.turn)
        if cell is None:
            return
        cs = cell_size(m.n)
        veil = pg.Surface((cs - 20, cs - 20), pg.SRCALPHA)
        veil.fill((*SLATE, int(110 + 90 * math.sin(self.now * 7))))
        self.canvas.blit(veil, veil.get_rect(center=cell_center(cell, m.n)))

    def draw_card(self):
        """The how-to card: a slate panel over the board."""
        title, *lines = modes.HOW_TO[self.card]
        c = self.canvas
        panel = pg.Rect(40, 270, 520, 290)
        c.blit(self.dim, panel, panel)
        pg.draw.rect(c, CHALK, panel, 2, border_radius=6)
        self.blit_text(title, 48, (300, 318), YELLOW, "title")
        y = 380
        for line in lines:
            for part in chalk.wrap(line, 24, 480):
                self.blit_text(part, 24, (300, y))
                y += 30
            y += 10
        self.blit_text("tap to close", 20, (300, 536), DIM)

    def draw_header(self):
        c, m = self.canvas, self.match
        if m.players > 2:
            live = m.phase in ("play", "cpu", "anim", "intro")
            self.draw_chips([(mark, m.name(mark), f"wins {m.score[mark]}", False) for mark in m.marks],
                            m.turn if live else None)
            c.blit(self.pause_icon, (276, 26))
            self.blit_text(f"round {m.round}", 24, (70, 50), DIM)
            if m.score["draw"]:
                self.blit_text(f"draws {m.score['draw']}", 22, (530, 50), DIM)
            return
        # header: names, whose turn it is, round and draws
        for mark, anchor in (("X", "topleft"), ("O", "topright")):
            label = chalk.text(m.name(mark), 38, m.colors[mark], "title")
            rect = label.get_rect(**{anchor: (42 if mark == "X" else 558, 28)})
            c.blit(label, rect)
            if m.turn == mark and m.phase in ("play", "cpu", "anim", "intro"):
                pg.draw.line(c, m.colors[mark], (rect.left + 2, rect.bottom + 2), (rect.right - 2, rect.bottom + 1), 3)
            extra = m.score[mark] - 15
            if extra > 0:
                self.blit_text(f"+{extra}", 22, (228 if mark == "X" else 372, 114), m.colors[mark])
        c.blit(self.pause_icon, (276, 26))
        if m.mode == "school":
            level = school.LEVELS[m.level]
            self.blit_text(f"level {m.level + 1}: {level['name']}", 26, (300, 104), YELLOW)
            self.blit_text(level["about"], 22, (300, 134), DIM)
            return
        self.blit_text(f"round {m.round}" + (" · ultimate" if m.mode == "ultimate" else ""), 26, (300, 104), DIM)
        if m.score["draw"]:
            self.blit_text(f"draws {m.score['draw']}", 22, (300, 134), DIM)

    def draw_chips(self, chips, turn):
        """One name per player along the top (3-4 players): mark, name, a line under it."""
        c, m = self.canvas, self.match
        width = W // len(chips)
        for k, (mark, name, sub, out) in enumerate(chips):
            cx = width * k + width // 2
            glyph = self.glyph_for(mark, m.colors[mark])
            glyph.set_alpha(90 if out else 255)
            c.blit(glyph, glyph.get_rect(center=(cx, 96)))
            size = 30
            label = chalk.text(name, size, DIM if out else m.colors[mark], "title")
            while label.get_width() > width - 16 and size > 16:
                size -= 2
                label = chalk.text(name, size, DIM if out else m.colors[mark], "title")
            rect = label.get_rect(center=(cx, 132))
            c.blit(label, rect)
            if turn == mark:
                pg.draw.line(c, m.colors[mark], (rect.left + 2, rect.bottom + 1), (rect.right - 2, rect.bottom), 3)
            self.blit_text(sub, 20, (cx, 160), DIM)

    def glyph_for(self, mark, color):
        """The small mark beside a name, in that player's colour."""
        key = (mark, color)
        if key not in self.glyph:
            self.glyph[key] = chalk.drawn(mark_strokes(mark, (20, 20), random.Random(8), 0.36, color), (40, 40))
        return self.glyph[key]

    def draw_cursor(self):
        c, m = self.canvas, self.match
        if m.phase == "play" and not self.paused:
            cs = cell_size(m.n)
            cell = self.cursor if self.keyboard else self.hover_cell
            cell = self.target(cell) if cell is not None and cell < len(m.board) else None
            if cell is not None:
                key = (m.turn, m.n, m.colors[m.turn])
                if key not in self.ghost:
                    self.ghost[key] = chalk.drawn(mark_strokes(m.turn, (cs // 2, cs // 2), random.Random(5), m.scale, m.colors[m.turn]),
                                                  (cs, cs))
                    self.ghost[key].set_alpha(55)
                x, y = cell_center(cell, m.n)
                c.blit(self.ghost[key], (x - cs // 2, y - cs // 2))
            if self.keyboard:
                r = pg.Rect(0, 0, cs - 24 * m.scale, cs - 24 * m.scale)
                r.center = cell_center(self.cursor, m.n)
                arm = 22 * m.scale
                for corner in ((r.topleft, 1, 1), (r.topright, -1, 1), (r.bottomleft, 1, -1), (r.bottomright, -1, -1)):
                    (x, y), sx, sy = corner
                    pg.draw.lines(c, DIM, False, [(x, y + arm * sy), (x, y), (x + arm * sx, y)], 3)

    def draw_footer(self):
        m = self.match
        # the line under the board
        if m.end and m.end.visible:
            return
        if m.phase == "over":
            who = m.result[0]
            color = DIM if who == "draw" else PINK if (m.vs_computer and who != "X") else m.colors[who]
            self.blit_text(m.banner, 54, (300, 676), color, "title")
        elif m.phase == "cpu":
            who = "thinking" if m.players == 2 else f"{m.name(m.turn)} is thinking"
            self.blit_text(who + "." * (int(self.now * 3) % 4), 30, (300, 686), m.colors[m.turn] if m.players > 2 else YELLOW)
            if m.note:
                self.blit_text(m.note, 22, (300, 720), PINK)
        elif m.phase in ("play", "anim", "intro") and m.human_turn():
            words = "your move" if m.vs_computer else f"{m.name(m.turn)}, your move"
            if m.clock_left and m.phase == "play":
                words += f"  {math.ceil(m.clock_left)}"
            self.blit_text(words, 30, (300, 686), PINK if 0 < m.clock_left <= 3 else m.colors[m.turn])
            if m.note:
                self.blit_text(m.note, 22, (300, 720), PINK)
            elif m.mode == "ultimate":
                free = m.forced is None or m.won[m.forced]
                self.blit_text("any open board" if free else "play in the lit board", 22, (300, 720), DIM)


async def main():
    pg.mixer.pre_init(22050, -16, 2, 512)
    pg.init()
    pg.display.set_caption("Tic Tac Toe")
    pg.display.set_icon(chalk.icon(64))
    app = App()
    clock = pg.time.Clock()
    while app.running:
        dt = min(clock.tick(60) / 1000, 0.05)
        for event in pg.event.get():
            app.handle(event)
        app.update(dt)
        app.draw()
        await asyncio.sleep(0)    # lets the browser breathe; harmless on the desktop
    pg.quit()
