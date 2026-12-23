"""Dots & Boxes, notebook edition: the screens, the input and the match itself."""
import asyncio
import math
import random
from pathlib import Path

import pygame as pg

from engine.sound import Mixer

from . import boards, logic, notebook, paper, store
from .endcard import EndCardMixin
from .online import ONLINE_SCENES, OnlineMixin
from .paper import ACCENT, H, INK as PEN, PAPER, PENCIL, RED, W
from .ui import (BOARD, INK, OK_KEYS, WEB, Button, Ink, Screen, box_rect, dot_pos, edge_at, edge_ends, gap,
                 star)

LEVELS = [("easy", "Easy", "makes plenty of mistakes"),
          ("medium", "Medium", "never hands you a box early"),
          ("hard", "Hard", "counts the chains at the end")]
HOW_TO = ["Notebook: ten pages against the computer, each with something new. Take more points "
          "than the computer to clear a page. Stars for clearing it, then for 60% and 75% of the points.",
          "Take turns drawing a line between two dots next to each other.",
          "Draw the fourth side of a box and it is yours: it gets coloured in and you move again.",
          "When every box is taken, or the leader can't be caught, most points wins the round. A tie is a draw.",
          "2 players: 4x4 boxes. 3 players: 5x5. 4 players: 6x6.",
          "15 seconds a move (blitz: 5). Run out and a line is drawn for you; online, miss three turns "
          "in a row or leave and you are out.",
          "Boards: gold boxes, shaped pages, pre-drawn lines, misère, blitz, blueprints, ink blots, "
          "ink tools. Tap ? by the board for its rules.",
          "Play Online: 2 to 4 at a table, with ratings. Quick match plays classic or the board of the "
          "week; a room plays any board, best of 1, 3 or 5, and 2v2 teams (not rated) with 4 players.",
          "Click or tap a line. Keyboard: arrows, then Enter. Esc pauses."]
CREDITS = [("Dots & Boxes, notebook edition", 34, PEN, "title"),
           ("made by niruddeshjatra", 26, PEN, "hand"),
           ("", 14, PENCIL, "hand"),
           ("fonts: Caveat Brush and Patrick Hand", 24, PENCIL, "hand"),
           ("(SIL Open Font License)", 22, PENCIL, "hand"),
           ("sounds: ElevenLabs, and Kenney (CC0)", 24, PENCIL, "hand"),
           ("", 14, PENCIL, "hand"),
           ("more games at niruddeshjatra.space/games", 24, ACCENT, "hand")]


NOTEBOOK_ORDER = [str(k + 1) for k in range(len(notebook.LEVELS))]   # pages as the save file names them

# a tap that started the game reaches it in its first moment; one made during loading never does
START_TAP = 1.0
HELP_SPOT = (40, 700)           # the "?" under the board that shows the board's how-to card again


class Match:
    def __init__(self, mode, level, players=2, board="classic"):
        self.mode, self.level, self.players = mode, level, players   # mode: cpu, online or notebook
        self.board = board if mode == "cpu" else None   # the board mode vs computer (online: the server's)
        self.page = notebook.LEVELS[level] if mode == "notebook" else None
        self.n = self.page["n"] if self.page else logic.SIZES[players]
        self.marks = logic.INKS[:players]
        self.lines = [""] * logic.edge_count(self.n)
        self.boxes = [""] * (self.n * self.n)
        self.taken = dict.fromkeys(self.marks, 0)  # boxes this round
        self.starter = self.turn = self.marks[0]
        self.score = dict.fromkeys(self.marks, 0)  # rounds won
        self.score["draw"] = 0
        self.round = 1
        self.result = None                        # winner or "draw" when the round ends
        self.got = 0                              # boxes the last line finished
        self.again_until = 0.0                    # show "again!" until then
        self.phase = "intro"                      # intro, play, cpu, anim, over, erase (online: live, ...)
        self.wait_until = self.erase_at = 0.0
        self.banner, self.hint = "", ""
        self.chain, self.clock_left = 0, 0.0      # boxes in a row this turn; seconds left (blitz)
        self.cleared = False                      # notebook: this page was won
        self.gold, self.hl = set(self.page["gold"] if self.page else ()), set()   # boxes worth 2
        self.misere, self.clock = False, 0        # fewest points wins; seconds a move for you (0: none)
        self.blots, self.cards, self.done_cards, self.tools = {}, {}, {}, {}   # per ink
        self.colors = dict(INK)                   # ink -> colour; online, a player's look can change theirs
        self.cut = self.early = self.safe_gone = self.hit = False
        self.armed = None                         # the ink tool picked up, waiting for its line or box
        self.callout, self.callout_until = "", 0.0
        self.end = None                           # the round or match card, while one is up
        self.tally, self.round_at = {"g": [], "t": 0}, None   # this round's scoring moves, for the card

    def name(self, mark):
        if self.mode in ("cpu", "notebook"):
            if mark == self.marks[0]:
                return "you"
            return "computer" if self.players == 2 else f"computer {self.marks.index(mark)}"
        return f"player {self.marks.index(mark) + 1}"

    def next_mark(self, mark):
        return self.marks[(self.marks.index(mark) + 1) % self.players]

    def human_turn(self):
        return self.turn == self.marks[0]


# ---------------------------------------------------------------- the app
BACK_LABELS = ("back", "main menu", "leave match")   # these sound like going back


class App(OnlineMixin, EndCardMixin):
    def __init__(self):
        self.screen = Screen()
        self.canvas = pg.Surface((W, H))
        self.base = paper.background()
        self.layer = pg.Surface((W, H), pg.SRCALPHA)   # pen drawn during a match
        self.data = store.load()
        self.sounds = Mixer.create(Path(__file__).parent / "sounds", self.data["volumes"], self.data["sound"])
        self.sounds.music_on = self.data["music"]
        self.hovering = False
        self.rng = random.Random()
        self.ink = Ink()
        self.running, self.paused = True, False
        self.now, self.shake = 0.0, 0.0
        self.match = None
        self.hover_edge, self.cursor, self.keyboard = None, 0, False
        self.eraser_at = None
        self.confirm_reset = False
        self.players = 2                                # 2, 3 or 4, chosen before a match
        self.over_buttons = []
        self.first_tap = START_TAP if WEB else 0.0
        self.card = None                                # the how-to card on screen, by board mode
        self.init_online()
        self._make_art()
        self.go("menu")

    def _make_art(self):
        rng = random.Random(21)
        self.arrow = paper.drawn([paper.line((4, 20), (38, 20), 4, PEN, rng),
                                  paper.line((26, 9), (40, 20), 4, PEN, rng),
                                  paper.line((40, 20), (26, 31), 4, PEN, rng)], (46, 40))
        self.pause_icon = paper.drawn([paper.arc((24, 24), 19, 19, -1.6, math.tau * 1.05, 3, PENCIL, rng),
                                       paper.line((19, 15), (19, 33), 4, PENCIL, rng),
                                       paper.line((29, 15), (29, 33), 4, PENCIL, rng)], (48, 48))
        art = [paper.line((150, 178), (450, 174), 5, ACCENT, rng, wobble=2.5)]
        art += paper.hatch((70, 52, 40, 40), paper.BLUE, rng) + paper.hatch((490, 52, 40, 40), RED, rng)
        art += [paper.line((70, 52), (110, 52), 4, paper.BLUE, rng), paper.line((110, 52), (110, 92), 4, RED, rng),
                paper.line((490, 92), (530, 92), 4, RED, rng), paper.line((490, 52), (490, 92), 4, paper.BLUE, rng)]
        self.menu_art = paper.drawn(art, (W, H))
        for x, y in ((70, 52), (110, 52), (70, 92), (110, 92), (490, 52), (530, 52), (490, 92), (530, 92)):
            pg.draw.circle(self.menu_art, PEN, (x, y), 5)
        self.no_arrow = pg.Surface((1, 1), pg.SRCALPHA)     # the card's buttons have no room for one
        self.glyph = {}                           # a coloured-in box per colour, for the name chips
        self.dots = {}                            # the board's dots, per board size
        for n in logic.SIZES.values():
            surf = pg.Surface((W, H), pg.SRCALPHA)
            for r in range(n + 1):
                for c in range(n + 1):
                    pg.draw.circle(surf, PEN, dot_pos(r, c, n), 6 if n < 6 else 5)
            self.dots[n] = surf
        self.eraser = paper.eraser()
        self.tool_btns = [Button("eraser", (150, 752), lambda: self.arm("eraser"), size=(180, 44), seed=171),
                          Button("highlighter", (450, 752), lambda: self.arm("highlight"), size=(180, 44),
                                 seed=172)]
        self.dim = pg.Surface((W, H), pg.SRCALPHA)
        self.dim.fill((*PAPER, 225))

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
            items = [("notebook", lambda: self.go("notebook")),
                     ("play vs computer", lambda: self.go("levels")),
                     ("play online", self.open_online),
                     ("leaderboard", lambda: self.go("leaderboard")),
                     ("how to play", lambda: self.go("howto")),
                     ("settings", lambda: self.go("settings")),
                     ("credits", lambda: self.go("credits"))]
            self.buttons = [Button(label, (300, 252 + k * 62), action, size=(330, 50), seed=k + 1)
                            for k, (label, action) in enumerate(items)]
        elif scene == "notebook":
            self.buttons = [Button(str(k + 1), (175 + (k % 2) * 250, 214 + (k // 2) * 92),
                                   lambda k=k: self.open_page(k), size=(230, 76),
                                   sub=page["name"], seed=60 + k) for k, page in enumerate(notebook.LEVELS)]
            self.buttons.append(back)
        elif scene == "levels":
            self.buttons = [Button(self.board_label(), (300, 196), self.next_board, size=(330, 46), seed=19)]
            self.focus = 1                         # Enter still starts Easy; vs computer is one-on-one
            for k, (level, label, about) in enumerate(LEVELS):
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

    def open_page(self, k):
        if store.unlocked(self.data, NOTEBOOK_ORDER, k):
            self.start("notebook", k)
        else:
            self.message = f"clear page {k} first"

    def player_buttons(self, y, scene):
        """The "2 / 3 / 4 players" choice: three small buttons in a row."""
        def pick(k):
            self.players = k
            self.go(scene)
            self.focus = k - 2
        return [Button(f"{k} players", (300 + (k - 3) * 140, y), lambda k=k: pick(k), size=(128, 46),
                       seed=150 + k, on=k == self.players) for k in (2, 3, 4)]

    def start(self, mode, level=None, players=None):
        self.match = Match(mode, level, 2 if mode in ("cpu", "notebook") else players or self.players,   # vs computer: one-on-one
                           board=self.cpu_board())
        self.cursor = 0
        self.layer.fill((0, 0, 0, 0))
        self.ink.queue.clear()
        self.paused, self.eraser_at, self.confirm_leave = False, None, False
        if mode == "online":
            self.pause_buttons = [Button("resume", (300, 350), self.resume, seed=41),
                                  Button("leave match", (300, 430), self.leave_match, size=(420, 58), seed=44)]
        else:
            self.pause_buttons = [Button("resume", (300, 350), self.resume, seed=41),
                                  Button("restart page" if mode == "notebook" else "restart match", (300, 430),
                                         lambda: self.start(mode, level, players), seed=42),
                                  Button("main menu", (300, 510), self.quit_match, seed=43)]
        self.go("play")
        self.begin_round()
        if mode == "cpu" and self.match.board != "classic":
            self.show_card(self.match.board, first_time=True)

    def cpu_board(self):
        board = self.data["options"].get("cpu_board", "classic")
        return board if board in boards.available(2, "cpu") else "classic"

    def board_label(self):
        return f"board: {boards.NAMES[self.cpu_board()]}"

    def next_board(self):
        choices = boards.available(2, "cpu")
        self.data["options"]["cpu_board"] = choices[(choices.index(self.cpu_board()) + 1) % len(choices)]
        store.save(self.data)
        for button in self.buttons:
            if button.action == self.next_board:
                button.label = self.board_label()

    def show_card(self, mode, first_time=False):
        """A board's how-to card. With first_time, only if it has not been seen yet."""
        if first_time and self.data["options"].get(f"seen_{mode}"):
            return
        self.card = mode

    def close_card(self):
        if self.card:
            self.data["options"][f"seen_{self.card}"] = True
            store.save(self.data)
        self.card = None

    def card_mode(self):
        m = self.match
        if m.mode == "online" and getattr(m, "view", None):
            return m.view["state"].get("rmode", "classic")
        return m.board or "classic"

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

    def begin_round(self, fast=False):
        m = self.match
        m.end, m.tally, m.round_at = None, {"g": [], "t": 0}, None
        self.sounds.music("play")
        m.hl, m.blots, m.early, m.safe_gone, m.armed = set(), {}, False, False, None
        if m.page:
            m.lines, m.boxes = notebook.setup(m.page)
        elif m.mode == "online":
            self.load_round()                     # the server's page
        elif m.board:
            b = boards.make_board(m.board, m.players, self.rng)
            m.n, m.lines, m.boxes, m.gold = b["n"], b["lines"], b["boxes"], b["gold"]
            m.misere, m.clock = b["misere"], b["clock"]
            m.cards = dict(zip(m.marks, boards.deal(self.rng, m.players))) if m.board == "blueprints" else {}
            m.tools = ({mark: {"eraser": True, "highlight": True} for mark in m.marks}
                       if m.board == "tools" else {})
        else:
            m.lines, m.boxes = [""] * logic.edge_count(m.n), [""] * (m.n * m.n)
        m.cut = logic.BLOCK in m.boxes
        if m.page or m.cut:
            self.page_dots = self.dots_for(m)
        for e, mark in enumerate(m.lines):
            if mark == logic.INKED:
                self.ink.add(paper.line(*edge_ends(e, m.n), 5, PENCIL, self.rng, wobble=1.0), self.now, 0.1)
        m.done_cards = {mark: [] for mark in m.marks}
        m.taken = dict.fromkeys(m.marks, 0)
        m.turn, m.result, m.got, m.phase = m.starter, None, 0, "intro"
        m.wait_until = self.now + (0.15 if fast else 0.4)
        self.sounds.play("paper")

    def dots_for(self, m):
        """A page's dots: only those on the corner of a box that is still on the page."""
        surf = pg.Surface((W, H), pg.SRCALPHA)
        n = m.n
        for r in range(n + 1):
            for c in range(n + 1):
                around = [(r - dr) * n + (c - dc) for dr in (0, 1) for dc in (0, 1)
                          if 0 <= r - dr < n and 0 <= c - dc < n]
                if any(m.boxes[b] != logic.BLOCK for b in around):
                    pg.draw.circle(surf, PEN, dot_pos(r, c, n), 6 if n < 6 else 5)
        return surf

    def next_turn(self):
        m = self.match
        if m.round_at is None:
            m.round_at = self.now
        if m.mode == "online":
            m.phase = "live"
        elif m.board == "blots" and m.marks[0] not in m.blots:
            m.phase = "blot"                      # everyone blots a box before the first line
        elif m.human_turn():
            m.phase = "play"
            m.clock_left = m.page["clock"] if m.page else m.clock
        else:
            m.phase, m.wait_until = "cpu", self.now + self.rng.uniform(0.35, 0.7)

    def draw_line(self, edge, mark, start=None):
        """Ink one line, and colour in any box it finished."""
        m = self.match
        a, b = edge_ends(edge, m.n)
        start = self.now if start is None else start
        self.ink.add(paper.line(a, b, 5, self.pen(mark), self.rng, wobble=1.0), start, 0.16)
        for box in logic.boxes_of(edge, m.n):
            if m.boxes[box] == mark and logic.drawn(m.lines, box, m.n) == 4:
                self.colour_box(box, mark, start + 0.16)
        self.sounds.play("paper")

    def colour_box(self, box, mark, start):
        r = box_rect(box, self.match.n).inflate(-12, -12)
        for k, stroke in enumerate(paper.hatch(r, self.pen(mark), self.rng, gap=8)):   # blotted: grey
            self.ink.add(stroke, start + k * 0.012, 0.05)

    def place(self, edge):
        m = self.match
        if m.mode == "online":
            self.place_online(edge)
            return
        was_open = [b for b in logic.boxes_of(edge, m.n) if not m.boxes[b]]
        took = m.chain
        m.got, m.hit = logic.apply(m.lines, m.boxes, edge, m.turn, m.n), False
        for b in was_open:
            if m.boxes[b] == m.turn and b in m.blots.values():   # a blotted box: closed, but nobody's
                m.boxes[b], m.got, m.hit = boards.BLOT, m.got - 1, True
        if m.got:
            m.tally["g"].append([m.turn, m.got, m.tally["t"]])
        else:
            m.tally["t"] += 1
        if m.hit:
            self.call("blot! no point")
        self.check_cards(m.turn)
        self.score_all()
        m.chain = m.chain + m.got if m.got else 0
        if not m.got and took and boards.double_cross(m.lines, m.boxes, m.n):
            self.call("double-cross!")
        self.draw_line(edge, m.turn)
        for b in was_open:
            if m.boxes[b] == boards.BLOT:
                self.colour_box(b, boards.BLOT, self.now + 0.16)
        m.phase = "anim"

    def call(self, words, seconds=2.0):
        """A line in the footer for a moment: double-cross, no safe lines left, a blot."""
        m = self.match
        m.callout, m.callout_until = words, self.now + seconds

    def score_all(self):
        m = self.match
        m.taken = {mark: boards.points(m.boxes, mark, m.gold, m.hl, m.done_cards.get(mark, ()))
                   for mark in m.marks}

    def check_cards(self, mark):
        """Blueprints: a card is done (+3) once its shape is all one ink, anywhere."""
        m = self.match
        for shape in m.cards.get(mark, ()):
            if shape not in m.done_cards[mark] and boards.fits(m.boxes, m.n, mark, shape):
                m.done_cards[mark].append(shape)
                self.call("blueprint! +3" if mark == m.marks[0] else f"{m.name(mark)}: a blueprint, +3")

    def pick_blot(self, box):
        """Ink blots: your secret box; the computer picks its own, then play starts."""
        m = self.match
        if m.mode == "online":
            return self.blot_online(box)
        if m.phase != "blot" or m.boxes[box]:
            return False
        m.blots[m.marks[0]] = box
        for mark in m.marks[1:]:
            m.blots[mark] = self.rng.choice([b for b in range(len(m.boxes)) if not m.boxes[b]])
        self.sounds.play("click")
        self.next_turn()
        return True

    def use_tool(self, kind, target):
        """Your eraser (a line) or highlighter (a box), once a round each."""
        m = self.match
        if m.mode == "online":
            return self.tool_online(kind, target)
        return m.phase == "play" and self._tool(m.marks[0], kind, target)

    def _tool(self, mark, kind, target):
        m = self.match
        if not m.tools.get(mark, {}).get(kind):
            return False
        if kind == "highlight":
            if m.boxes[target] or target in m.gold or target in m.hl:
                return False
            m.hl.add(target)
        else:
            if m.lines[target] in ("", logic.BLOCK) or any(
                    m.boxes[b] and m.boxes[b] != logic.BLOCK for b in logic.boxes_of(target, m.n)):
                return False
            m.lines[target] = ""
            self.repaint()
        m.tools[mark][kind], m.armed = False, None
        self.score_all()
        self.sounds.play("erase" if kind == "eraser" else "click")
        return True

    def cpu_tools(self):
        """The computer's ink tools: highlight a box it is about to take; rub out a line
        when no safe line is left and that brings one back."""
        m = self.match
        tools, n = m.tools.get(m.turn), m.n
        if not tools:
            return
        if tools["highlight"]:
            for b in range(n * n):
                if not m.boxes[b] and logic.drawn(m.lines, b, n) == 3 and self._tool(m.turn, "highlight", b):
                    break
        if tools["eraser"] and not boards.safe_count(m.lines, m.boxes, n):
            for e, mark in enumerate(m.lines):
                if mark in INK:
                    trial = list(m.lines)
                    trial[e] = ""
                    if boards.safe_count(trial, m.boxes, n) and self._tool(m.turn, "eraser", e):
                        break

    def repaint(self):
        """Draws the page again from scratch (after a line is rubbed out)."""
        m = self.match
        self.ink.queue.clear()
        self.layer.fill((0, 0, 0, 0))
        start = self.now - 1
        for e, mark in enumerate(m.lines):
            if mark == logic.INKED or mark in INK:
                color = PENCIL if mark == logic.INKED else self.pen(mark)
                self.ink.add(paper.line(*edge_ends(e, m.n), 5, color, self.rng, wobble=1.0), start, 0.1)
        for b, mark in enumerate(m.boxes):
            if mark in INK or mark == boards.BLOT:
                self.colour_box(b, mark, start)

    def my_mark(self):
        m = self.match
        return m.mine if m.mode == "online" else m.marks[0]

    def tool_buttons(self):
        """Ink tools: the eraser and highlighter buttons, while it is your move."""
        m = self.match
        if not m or self.paused or self.card or m.phase != "play" or not m.tools.get(self.my_mark()):
            return []
        for button in self.tool_btns:
            button.on = m.armed == ("eraser" if button.label == "eraser" else "highlight")
        return self.tool_btns

    def arm(self, kind):
        m = self.match
        if m.tools.get(self.my_mark(), {}).get(kind):
            m.armed = None if m.armed == kind else kind
            self.sounds.play("click")

    def tool_click(self, pos):
        for button in self.tool_buttons():
            kind = "eraser" if button.label == "eraser" else "highlight"
            if button.rect.collidepoint(pos) and self.match.tools[self.my_mark()][kind]:
                button.action()
                return True
        return False

    def box_at(self, pos):
        m = self.match
        return next((b for b in range(m.n * m.n) if box_rect(b, m.n).collidepoint(pos)), None)

    def use_armed(self, pos):
        """A tap with a tool picked up: the line to rub out or the box to highlight."""
        m = self.match
        target = edge_at(pos, m.n) if m.armed == "eraser" else self.box_at(pos)
        if target is not None:
            self.use_tool(m.armed, target)

    def safe_note(self):
        m = self.match
        k = boards.safe_count(m.lines, m.boxes, m.n)
        return f"safe lines: {k}" if k else ""

    def after_place(self):
        m = self.match
        self.score_all()
        if not m.page and not all(m.boxes):
            left = boards.remaining(m.boxes, m.gold, m.hl, sum(t["highlight"] for t in m.tools.values()),
                                    sum(len(c) - len(m.done_cards.get(k, ())) for k, c in m.cards.items()))
            m.early = boards.settled(m.taken, left, m.misere)
        if all(m.boxes) or m.early:
            top = (min if m.misere else max)(m.taken.values())
            leaders = [mark for mark in m.marks if m.taken[mark] == top]
            m.result = leaders[0] if len(leaders) == 1 else "draw"
            self.finish_round()
            return
        if not m.safe_gone and not boards.safe_count(m.lines, m.boxes, m.n):
            m.safe_gone = True
            self.call("no safe lines left")
        if m.got and not m.hit:
            m.again_until = self.now + 1.2
            self.sounds.play("win" if m.human_turn() else "click")
        else:
            m.turn = m.next_mark(m.turn)
        self.next_turn()

    def finish_round(self):
        m = self.match
        who = m.result
        m.score[who] += 1
        m.phase, m.hint = "over", ""
        me = m.marks[0]
        if who == "draw":
            m.banner = "it's a draw"
            self.sounds.play("draw")
        else:
            m.banner = "you win!" if m.mode == "cpu" and who == me else f"{m.name(who)} wins!"
            self.sounds.play("lose" if m.mode == "cpu" and who != me else "win")
            self.shake = 0.2
            if m.early:
                m.hint = f"{m.name(who)} can't be caught"
        if m.page:
            self.finish_page()
        if m.mode == "cpu":
            outcome = "win" if who == me else "draw" if who == "draw" else "loss"
            if store.record(self.data, m.level, outcome) and self.data["streak"] >= 2:
                m.hint = f"new best: {self.data['streak']} wins in a row!"
            store.save(self.data)
        self.show_round_card()

    def show_round_card(self):
        m = self.match
        me, winner = m.marks[0], None if m.result == "draw" else m.result
        tone = "win" if m.cleared or (winner == me and not m.page) else "draw" if not winner else "lose"
        took = {"g": m.tally["g"], "s": self.now - (self.now if m.round_at is None else m.round_at)}
        gold = self.chain_gold(took["g"], {me}) or ("" if m.page or not m.hint.startswith("new best") else m.hint)
        kw = {"stats": self.card_stats([took], {me}, winner, m.misere), "gold": gold,
              "lines": [m.hint] if m.hint and m.hint != gold else []}
        if m.page:
            last = m.level + 1 == len(notebook.LEVELS)
            label = "try again" if not m.cleared else "done" if last else "next page"
            kw.update({"stars": m.stars} if m.cleared else {"score": [m.taken["blue"], m.taken["red"]]})
        else:
            label = "next round"
            kw.update(score=[m.score[k] for k in m.marks], gained=m.marks.index(winner) if winner else None)
        self.make_card(m.banner, tone, [(label, self.next_round)], **kw)
        if m.page:
            self.sounds.music("win" if m.cleared else "lose")

    def finish_page(self):
        """One round is a page: more points than the computer clears it and earns stars."""
        m = self.match
        mine, theirs = m.taken["blue"], m.taken["red"]
        stars = notebook.stars(mine, theirs, m.page)
        if not stars:
            m.banner = "the computer wins" if theirs > mine else "a tie"
            return
        m.cleared, m.stars = True, stars
        better = store.award(self.data, NOTEBOOK_ORDER[m.level], stars)
        store.save(self.data)
        m.banner = "page cleared!"
        last = m.level + 1 == len(notebook.LEVELS)
        m.hint = "you filled the notebook!" if last else "a new best" if better else ""

    def next_round(self):
        m = self.match
        if m.page:
            if not m.cleared:
                self.start("notebook", m.level)
            elif m.level + 1 < len(notebook.LEVELS):
                self.start("notebook", m.level + 1)
            else:
                self.quit_match()
                self.go("notebook")
            return
        m.starter = m.next_mark(m.starter)
        m.round += 1
        m.phase, m.erase_at, m.end = "erase", self.now, None
        self.sounds.play("erase")

    def update_erase(self):
        """The eraser rubs the page out in three passes, then a new round starts."""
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
        if p >= 1:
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
        self.shake = max(0.0, self.shake - dt)
        self.update_online(dt)
        m = self.match
        online = self.scene == "play" and m is not None and m.mode == "online"
        if self.scene != "play" or m is None or (self.paused and not online):
            return
        if self.card and not online:         # the game waits while its how-to card is up
            return
        self.now += dt                       # an online match goes on while paused: the clock is real
        self.ink.update(self.layer, self.now)
        if m.end:
            m.end.update(dt)
        if online and m.phase != "intro" and m.phase != "erase":
            self.update_online_match()
        elif m.phase == "intro" and self.now >= m.wait_until:
            self.next_turn()
        elif m.phase == "anim" and not self.ink.busy():
            self.after_place()
        elif m.phase == "play" and m.clock_left:
            m.clock_left = max(0.0, m.clock_left - dt)
            if not m.clock_left:                           # out of time: a line is drawn for you
                self.place(logic.auto_edge(m.lines, m.boxes, m.n, self.rng))
        elif m.phase == "cpu" and self.now >= m.wait_until:
            level = m.page["teacher"] if m.page else m.level
            self.cpu_tools()
            self.place(logic.choose_edge(m.lines, m.boxes, m.n, level, self.rng, misere=m.misere))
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
            self.hover_edge, self.keyboard = edge_at(pos, self.match.n), False

    def click(self, pos):
        if self.fields and not WEB and self.fields.click(pos):
            return
        if self.fields and not WEB:
            self.fields.focus = None
        for button in self.active_buttons():
            if button.rect.collidepoint(pos):
                if not self.card_blocks():
                    self.press(button)
                return
        if self.scene != "play" or self.paused:
            return
        if self.card:
            self.close_card()
            return
        m = self.match
        if math.dist(pos, (300, 50)) < 28:
            self.paused, self.focus = True, 0
        elif m.mode == "online" and self.sticker_key(pos):
            self.send_sticker(self.sticker_key(pos))
        elif not m.page and not self.online_over_screen() and math.dist(pos, HELP_SPOT) < 24:
            self.show_card(self.card_mode())
        elif self.tool_click(pos):
            pass
        elif m.phase == "blot":
            box = self.box_at(pos)
            if box is not None:
                self.pick_blot(box)
        elif m.phase == "play" and m.armed:
            self.use_armed(pos)
        elif m.phase == "play":
            e = edge_at(pos, m.n)
            if e is not None and not m.lines[e]:
                self.place(e)

    def step_cursor(self, dx, dy):
        """Move the keyboard cursor to the nearest line in that direction."""
        m = self.match
        (x1, y1), (x2, y2) = edge_ends(self.cursor, m.n)
        here = ((x1 + x2) / 2, (y1 + y2) / 2)
        best, best_d = self.cursor, None
        for e in range(len(m.lines)):
            (a1, b1), (a2, b2) = edge_ends(e, m.n)
            x, y = (a1 + a2) / 2 - here[0], (b1 + b2) / 2 - here[1]
            ahead = x * dx + y * dy
            if ahead <= 1 or m.lines[e] == logic.BLOCK:
                continue
            d = ahead + 2 * abs(x * dy - y * dx)          # prefer straight ahead
            if best_d is None or d < best_d:
                best, best_d = e, d
        self.cursor = best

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
        if self.card:
            self.close_card()
            return
        m = self.match
        if key in (pg.K_e, pg.K_h) and m.phase == "play":
            self.arm("eraser" if key == pg.K_e else "highlight")
        elif key in (pg.K_ESCAPE, pg.K_p):
            self.paused, self.focus = True, 0
        elif m.phase == "play":
            moves = {pg.K_LEFT: (-1, 0), pg.K_RIGHT: (1, 0), pg.K_UP: (0, -1), pg.K_DOWN: (0, 1)}
            if key in moves:
                self.step_cursor(*moves[key])
                self.keyboard = True
            elif key in OK_KEYS and not m.lines[self.cursor]:
                self.place(self.cursor)

    # ---------------------------------------------------------- drawing

    def blit_text(self, words, size, center, color=PEN, kind="hand"):
        surf = paper.text(words, size, color, kind)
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
        shake = (0, 0)
        if self.shake:
            shake = (self.rng.uniform(-3, 3), self.rng.uniform(-3, 3))
        self.screen.present(c, shake)

    def draw_page(self):
        scene = self.scene
        if scene == "menu":
            self.canvas.blit(self.menu_art, (0, 0))
            self.blit_text("Dots & Boxes", 88, (300, 118), kind="title")
            self.blit_text("a graph-paper classic", 28, (300, 208), PENCIL)
            self.blit_text(self._record_line(), 22, (300, 706), PENCIL)
        elif scene == "notebook":
            self.blit_text("notebook", 60, (300, 82), kind="title")
            total = sum(self.data["stars"].get(k, 0) for k in NOTEBOOK_ORDER)
            self.blit_text(self.message or f"{total} of {3 * len(NOTEBOOK_ORDER)} stars", 24, (300, 142),
                           RED if self.message else PENCIL)
            self.draw_page_marks()
        elif scene == "levels":
            self.blit_text("pick your opponent", 56, (300, 110), kind="title")
            self.blit_text("you draw in blue, the computer in red", 24, (300, 252), PENCIL)
        elif scene == "settings":
            self.blit_text("settings", 64, (300, 130), kind="title")
            best = self.data["best_streak"]
            if best:
                self.blit_text(f"best win streak vs computer: {best}", 24, (300, 500), PENCIL)
        elif scene == "howto":
            self.blit_text("how to play", 64, (300, 100), kind="title")
            for line, y, size in self.howto_lines():
                self.blit_text(line, size, (300, y))
        elif scene == "credits":
            self.blit_text("credits", 64, (300, 110), kind="title")
            y = 200
            for words, size, color, kind in CREDITS:
                if words:
                    self.blit_text(words, size, (300, y), color, kind)
                y += size + 18

    def howto_lines(self):
        """The how-to text as (line, y, size), at the largest size that ends above the back button."""
        for size in range(25, 17, -1):
            y, out = 170, []
            for para in HOW_TO:
                for line in paper.wrap(para, size, 500):
                    out.append((line, y, size))
                    y += size + 6
                y += size // 2
            if y - size // 2 < 640:
                return out
        return out

    def draw_page_marks(self):
        """Each page's best stars in its corner, or a padlock while it is closed."""
        c = self.canvas
        for k, button in enumerate(self.buttons[:len(NOTEBOOK_ORDER)]):
            r = button.rect
            if not store.unlocked(self.data, NOTEBOOK_ORDER, k):
                body = pg.Rect(r.right - 30, r.top + 14, 18, 14)
                pg.draw.arc(c, PENCIL, (body.left + 3, body.top - 9, 12, 16), 0, math.pi, 2)
                pg.draw.rect(c, PENCIL, body)
                continue
            got = self.data["stars"].get(NOTEBOOK_ORDER[k], 0)
            for i in range(3):
                star(c, (r.right - 20 - (2 - i) * 18, r.top + 16), 7, ACCENT if i < got else PENCIL, i < got)

    def _record_line(self):
        totals = {o: sum(row[o] for row in self.data["record"].values()) for o in store.OUTCOMES}
        if not any(totals.values()):
            return "no games yet. the page is blank."
        return (f"vs computer: {totals['win']} won · {totals['draw']} drawn · {totals['loss']} lost"
                f" · best streak {self.data['best_streak']}")

    def draw_match(self):
        c, m = self.canvas, self.match
        if m.mode == "online":
            self.draw_online_header()
        else:
            self.draw_header()
        c.blit(self.layer, (0, 0))
        self.draw_cursor()
        c.blit(self.page_dots if m.page or m.cut else self.dots[m.n], (0, 0))
        for b in m.gold:                                     # a gold star: this box is worth 2
            r = box_rect(b, m.n)
            star(c, r.center, max(9, r.width // 5), ACCENT, not m.boxes[b])
        self.draw_marks()
        if self.eraser_at:
            x, y = self.eraser_at
            c.blit(self.eraser, (x - 50, y - 20))
        if m.mode == "online":
            self.draw_online_footer()
        else:
            self.draw_footer()
        self.draw_extras()
        self.draw_end_card()
        if self.card:
            self.draw_card()
        if self.paused:
            c.blit(self.dim, (0, 0))
            self.blit_text("paused", 72, (300, 230), kind="title")
            if m.mode == "online":
                self.blit_text("the clock keeps running", 26, (300, 290), PENCIL)

    def draw_header(self):
        m = self.match
        live = m.phase in ("play", "cpu", "anim", "intro")
        if m.page:
            self.draw_chips([(mark, m.name(mark), f"{m.taken[mark]} points", False) for mark in m.marks],
                            m.turn if live else None)
            self.canvas.blit(self.pause_icon, (276, 26))
            self.blit_text(f"page {m.level + 1}", 24, (96, 38), PENCIL)
            self.blit_text(m.page["name"], 20, (96, 62), PENCIL)
            two, three = notebook.targets(m.page)
            self.blit_text(f"of {notebook.total(m.page)}: {two} for 2 stars", 18, (512, 38), PENCIL)
            self.blit_text(f"{three} for 3 stars", 18, (512, 60), PENCIL)
            self.blit_text(m.page["about"], 20, (300, 658), PENCIL)
            return
        unit = "boxes" if m.board == "classic" else "points"
        self.draw_chips([(mark, m.name(mark), f"{m.taken[mark]} {unit} · won {m.score[mark]}", False)
                         for mark in m.marks], m.turn if live else None)
        self.canvas.blit(self.pause_icon, (276, 26))
        self.blit_text(f"round {m.round}", 24, (80, 50), PENCIL)
        if m.score["draw"]:
            self.blit_text(f"draws {m.score['draw']}", 22, (520, 50), PENCIL)

    def online_over_screen(self):
        """The match card's buttons may take the row where the "?" sits."""
        m = self.match
        return m.mode == "online" and m.phase == "over" or bool(m.end and m.end.visible)

    def pen(self, mark):
        """The colour an ink draws in: its own, or its player's look online."""
        m = self.match
        return m.colors[mark] if m and mark in m.colors else INK.get(mark, PENCIL)

    def glyph_for(self, color):
        if color not in self.glyph:
            g = random.Random(8)
            self.glyph[color] = paper.drawn(paper.hatch((6, 6, 28, 28), color, g, gap=6)
                                            + paper.box((6, 6, 28, 28), color, 3, g), (40, 40))
        return self.glyph[color]

    def draw_chips(self, chips, turn):
        """One name per player along the top: their ink, their name, a line under whoever is on turn."""
        c = self.canvas
        width = W // len(chips)
        for k, (mark, name, sub, out) in enumerate(chips):
            cx = width * k + width // 2
            glyph = self.glyph_for(self.pen(mark))
            glyph.set_alpha(90 if out else 255)
            c.blit(glyph, glyph.get_rect(center=(cx, 98)))
            color = PENCIL if out else self.pen(mark)
            size = 30
            label = paper.text(name, size, color, "title")
            while label.get_width() > width - 16 and size > 16:
                size -= 2
                label = paper.text(name, size, color, "title")
            rect = label.get_rect(center=(cx, 134))
            c.blit(label, rect)
            if turn == mark:
                pg.draw.line(c, self.pen(mark), (rect.left + 2, rect.bottom + 1), (rect.right - 2, rect.bottom), 3)
            self.blit_text(sub, 19, (cx, 161), PENCIL)

    def draw_cursor(self):
        c, m = self.canvas, self.match
        if m.phase != "play" or self.paused:
            return
        e = self.cursor if self.keyboard else self.hover_edge
        if e is None or m.lines[e]:
            return
        a, b = edge_ends(e, m.n)
        pg.draw.line(c, paper.mix(self.pen(m.turn), PAPER, 0.65), a, b, 6)
        if self.keyboard:
            mid = ((a[0] + b[0]) // 2, (a[1] + b[1]) // 2)
            pg.draw.circle(c, ACCENT, mid, max(8, gap(m.n) // 7), 3)

    def draw_footer(self):
        m = self.match
        if m.end and m.end.visible:
            return
        if m.phase == "over":
            who = m.result
            me = m.marks[0]
            color = PENCIL if who == "draw" else RED if (m.mode == "cpu" and who != me) else self.pen(who)
            self.blit_text(m.banner, 54, (300, 690), color, "title")
        else:
            line = self.footer_line()
            if line:
                self.blit_text(line[0], 30, (300, 700), line[1])

    def footer_line(self):
        """What the footer says during play, and in what colour."""
        m = self.match
        if self.now < m.callout_until:
            return m.callout, ACCENT
        if m.phase == "blot":
            return "tap a box to blot it (only you see it)", PEN
        if m.armed:
            return ("tap a line to rub out" if m.armed == "eraser" else "tap an open box to highlight"), ACCENT
        if self.now < m.again_until and m.phase in ("play", "cpu", "anim"):
            if m.chain >= 2:
                words = f"chain x{m.chain}!" + (" go again" if m.human_turn() else "")
            else:
                words = "a box! go again" if m.human_turn() else f"{m.name(m.turn)} goes again"
            return words, self.pen(m.turn)
        if m.phase == "cpu":
            who = "thinking" if m.players == 2 else f"{m.name(m.turn)} is thinking"
            return who + "." * (int(self.now * 3) % 4), self.pen(m.turn)
        if m.phase in ("play", "anim", "intro") and m.human_turn():
            words = "your move"
            if m.clock_left and m.phase == "play":
                words += f"  {math.ceil(m.clock_left)}"
            return words, RED if 0 < m.clock_left <= 1.5 else self.pen(m.turn)
        return None

    def draw_marks(self):
        """On the page: highlighted boxes, and blots (yours while playing, everyone's at the end)."""
        c, m = self.canvas, self.match
        for b in m.hl:
            tint = pg.Surface(box_rect(b, m.n).inflate(-8, -8).size, pg.SRCALPHA)
            tint.fill((250, 214, 60, 90))
            c.blit(tint, box_rect(b, m.n).inflate(-8, -8))
            star(c, box_rect(b, m.n).center, max(9, box_rect(b, m.n).width // 5), ACCENT, False)
        show = m.blots if m.phase in ("over", "between") else {k: v for k, v in m.blots.items() if k == self.my_mark()}
        for mark, b in show.items():
            if m.boxes[b] != boards.BLOT:
                x, y = box_rect(b, m.n).center
                r = max(6, gap(m.n) // 8)
                for dx, dy, k in ((0, 0, 1.0), (-r, r // 2, 0.5), (r, -r // 2, 0.45), (r // 2, r, 0.4)):
                    pg.draw.circle(c, self.pen(mark), (x + dx, y + dy), int(r * k))

    def draw_extras(self):
        """Under the board: the safe-line count, the "?", tools and blueprint cards."""
        c, m = self.canvas, self.match
        if m.page:
            return
        if m.phase != "over":
            note = self.safe_note()
            if note:
                self.blit_text(note, 20, (300, 662), PENCIL)
        if (m.board or m.mode == "online") and not self.online_over_screen():
            pg.draw.circle(c, PENCIL, HELP_SPOT, 16, 2)
            self.blit_text("?", 24, HELP_SPOT, PENCIL)
        for button in self.tool_buttons():
            kind = "eraser" if button.label == "eraser" else "highlight"
            if m.tools[self.my_mark()][kind]:
                button.draw(c, False, self.arrow)
        hands = [(self.my_mark(), m.cards.get(self.my_mark(), ()))]
        if m.phase in ("over", "between"):
            hands += [(mark, cards) for mark, cards in m.cards.items() if mark != self.my_mark()]
        x = 300 - 45 * sum(len(cards) for _, cards in hands) + 15
        for mark, cards in hands:
            for shape in cards:
                done = shape in m.done_cards.get(mark, ())
                for r, col in boards.SHAPES[shape][0]:
                    rect = pg.Rect(x + col * 10, 752 + r * 10, 9, 9)
                    pg.draw.rect(c, self.pen(mark), rect, 0 if done else 1)
                x += 90

    def draw_card(self):
        """The how-to card: a slip of paper over the board."""
        c = self.canvas
        title, *lines = boards.HOW_TO[self.card]
        panel = pg.Rect(70, 300, 460, 210)
        pg.draw.rect(c, PAPER, panel)
        pg.draw.rect(c, PEN, panel, 3)
        self.blit_text(title, 44, (300, 345), PEN, "title")
        for k, line in enumerate(lines):
            self.blit_text(line, 23, (300, 400 + k * 30), PEN)
        self.blit_text("tap to go on", 20, (300, 482), PENCIL)


async def main():
    pg.mixer.pre_init(22050, -16, 2, 512)
    pg.init()
    pg.display.set_caption("Dots & Boxes")
    pg.display.set_icon(paper.icon(64))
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
