"""Snake, pocket LCD edition: the screens, the input and the match itself."""
import asyncio
import math
import random
from pathlib import Path

import pygame as pg

from engine.sound import Mixer

from . import logic, look, store
from .look import ACCENT, CELL, H, INK as PEN, PAPER, PENCIL, RED, W
from .online import ONLINE_SCENES, OnlineMixin
from .ui import ARROWS, BOARD, OK_KEYS, PAD, WEB, Button, Screen, pad_at, pad_rect, swipe

LEVELS = [("easy", "Easy", "wanders off now and then"),
          ("medium", "Medium", "heads straight for the food"),
          ("hard", "Hard", "never boxes itself in")]
HOW_TO = ["Steer your snake to the food. Every bite makes it longer.",
          "Hit a wall, yourself or another snake and you crash. Two heads meeting both crash.",
          "Last snake moving wins the round. After 2 minutes the longest snake still moving wins.",
          "Each player has a pattern: solid, hollow, striped or dotted. Yours is shown at the top.",
          "Play Online: 2 to 4 snakes on one board, with ratings. One player's device runs the "
          "board and the others see it live.",
          "Arrow keys or WASD, swipe on the board, or tap the pad. Esc pauses."]
CREDITS = [("Snake, pocket LCD edition", 34, PEN, "title"),
           ("made by niruddeshjatra", 26, PEN, "hand"),
           ("", 12, PENCIL, "hand"),
           ("font: pygame's own, made blocky", 22, PENCIL, "hand"),
           ("sounds: ElevenLabs, and Kenney (CC0)", 22, PENCIL, "hand"),
           ("", 12, PENCIL, "hand"),
           ("more games at", 22, PENCIL, "hand"),
           ("niruddeshjatra.space/games", 22, ACCENT, "hand")]


# a tap that started the game reaches it in its first moment; one made during loading never does
START_TAP = 1.0


class Match:
    def __init__(self, mode, level, players=2):
        self.mode, self.level, self.players = mode, level, players   # mode: "cpu" or "online"
        self.state = None
        self.you = 1
        self.phase = "count"                    # count, play, over (online: also joining)
        self.count = 3.0                        # countdown seconds
        self.clock = logic.TIME_LIMIT           # seconds left in the round
        self.acc = 0.0
        self.round = 1
        self.wins = {}
        self.draws = 0
        self.result = None
        self.banner, self.hint, self.note = "", "", ""
        self.seat_names = {k: self.cpu_name(k) for k in range(1, players + 1)}
        self.chan, self.host = None, False

    def cpu_name(self, seat):
        if seat == 1:
            return "you"
        return "computer" if self.players == 2 else f"computer {seat - 1}"

    def pattern(self, seat):
        return logic.PATTERNS[int(seat) - 1]


# ---------------------------------------------------------------- the app
BACK_LABELS = ("back", "main menu", "leave match")   # these sound like going back


class App(OnlineMixin):
    def __init__(self):
        self.screen = Screen()
        self.canvas = pg.Surface((W, H))
        self.base = look.background()
        self.data = store.load()
        self.sounds = Mixer.create(Path(__file__).parent / "sounds", self.data["volumes"], self.data["sound"])
        self.hovering = False
        self.rng = random.Random()
        self.running, self.paused = True, False
        self.now, self.shake = 0.0, 0.0
        self.match = None
        self.confirm_reset = False
        self.players = 2                                # 2, 3 or 4, chosen before a match
        self.over_buttons = []
        self.drag_from = None
        self.first_tap = START_TAP if WEB else 0.0
        self.init_online()
        self._make_art()
        self.go("menu")

    def _make_art(self):
        self.arrow = pg.Surface((46, 40), pg.SRCALPHA)
        pg.draw.polygon(self.arrow, PEN, [(10, 8), (36, 20), (10, 32)])
        self.pause_icon = pg.Surface((48, 48), pg.SRCALPHA)
        pg.draw.rect(self.pause_icon, PEN, (6, 6, 36, 36), 3)
        pg.draw.rect(self.pause_icon, PEN, (17, 15, 5, 18))
        pg.draw.rect(self.pause_icon, PEN, (27, 15, 5, 18))
        self.swatch = {}
        for p in logic.PATTERNS:
            surf = pg.Surface((32, 32), pg.SRCALPHA)
            look.cell(surf, 0, 0, p, 32)
            self.swatch[p] = surf
        self.dim = pg.Surface((W, H), pg.SRCALPHA)
        self.dim.fill((*PAPER, 225))
        self.board_frame = pg.Surface((W, H), pg.SRCALPHA)
        pg.draw.rect(self.board_frame, PEN, BOARD.inflate(8, 8), 3)

    # ---------------------------------------------------------- screens

    def go(self, scene):
        self.scene, self.focus, self.confirm_reset = scene, 0, False
        if self.fields:
            self.fields.close()
            self.fields = None
        self.message = ""
        back = Button("back", (300, 700), lambda: self.go("menu"), size=(200, 52), seed=9)
        if scene in ONLINE_SCENES:
            self.buttons = self.online_buttons(scene)
        elif scene == "menu":
            items = [("play vs computer", lambda: self.go("levels")),
                     ("play online", self.open_online),
                     ("leaderboard", lambda: self.go("leaderboard")),
                     ("how to play", lambda: self.go("howto")),
                     ("settings", lambda: self.go("settings")),
                     ("credits", lambda: self.go("credits"))]
            self.buttons = [Button(label, (300, 300 + k * 64), action, size=(330, 50), seed=k + 1)
                            for k, (label, action) in enumerate(items)]
        elif scene == "levels":
            self.buttons = []                      # vs computer is always one-on-one
            for k, (level, label, about) in enumerate(LEVELS):
                row = self.data["record"][level]
                if any(row.values()):
                    about += f"  {row['win']}-{row['draw']}-{row['loss']}"
                self.buttons.append(Button(label, (300, 318 + k * 106), lambda lv=level: self.start("cpu", lv),
                                           size=(400, 86), sub=about, seed=k + 11))
            self.buttons.append(back)
        elif scene == "settings":
            self.buttons = [Button(self._sound_label(), (300, 280), self.toggle_sound, seed=31),
                            Button("reset my record", (300, 370), self.reset_record, seed=32), back]
        elif scene in ("howto", "credits"):
            self.buttons = [back]
        else:
            self.buttons = []

    def player_buttons(self, y, scene):
        """The "2 / 3 / 4 players" choice: three small buttons in a row."""
        def pick(k):
            self.players = k
            self.go(scene)
            self.focus = k - 2
        return [Button(f"{k} snakes", (300 + (k - 3) * 140, y), lambda k=k: pick(k), size=(128, 46),
                       seed=150 + k, on=k == self.players) for k in (2, 3, 4)]

    def start(self, mode, level=None, players=None):
        old = self.match
        if old and old.chan:
            old.chan.close()
        self.match = Match(mode, level, 2 if mode == "cpu" else players or self.players)   # vs computer: one-on-one
        self.paused, self.confirm_leave = False, False
        if mode == "online":
            self.pause_buttons = [Button("resume", (300, 350), self.resume, seed=41),
                                  Button("leave match", (300, 430), self.leave_match, size=(420, 58), seed=44)]
        else:
            self.pause_buttons = [Button("resume", (300, 350), self.resume, seed=41),
                                  Button("restart match", (300, 430), lambda: self.start(mode, level, players),
                                         seed=42),
                                  Button("main menu", (300, 510), self.quit_match, seed=43)]
            self.begin_round()
        self.go("play")

    def quit_match(self):
        if self.match and self.match.chan:
            self.match.chan.close()
        self.paused, self.match, self.watch = False, None, None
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

    def reset_record(self):
        if not self.confirm_reset:
            self.confirm_reset = True
            self.buttons[1].label = "tap again to erase it"
            return
        sound = self.data["sound"]
        self.data = store.defaults()
        self.data["sound"] = sound
        store.save(self.data)
        self.confirm_reset = False
        self.buttons[1].label = "record erased"

    # ---------------------------------------------------------- a match

    def begin_round(self):
        m = self.match
        m.state = logic.new_game(m.players, self.rng)
        m.phase, m.count, m.clock, m.acc, m.result = "count", 3.0, logic.TIME_LIMIT, 0.0, None
        self.sounds.play("click")

    def steer(self, d):
        m = self.match
        if not m or m.phase not in ("count", "play") or not m.state:
            return
        me = str(m.you)
        if m.mode == "online" and not m.host:
            if m.chan:
                m.chan.send("turn", {"seat": me, "dir": d})
            return
        logic.turn(m.state, me, d)

    def tick(self, bots):
        """One step of the board: computer snakes choose, everyone moves, sounds play."""
        m = self.match
        st = m.state
        for seat, level in bots:
            if st["snakes"][seat]["alive"]:
                logic.turn(st, seat, logic.bot_dir(st, seat, level, self.rng))
        before = {k: len(s["body"]) + s["grow"] for k, s in st["snakes"].items()}
        dead = logic.step(st, self.rng)
        self.react(before, dead)

    def react(self, before, dead):
        m = self.match
        me = str(m.you)
        if me in dead:
            self.sounds.play("lose")
            self.shake = 0.3
        elif dead:
            self.sounds.play("draw")
        s = m.state["snakes"].get(me)
        if s and s["alive"] and len(s["body"]) + s["grow"] > before.get(me, 0):
            self.sounds.play("eat")

    def finish_round(self, winner):
        m = self.match
        m.phase, m.result, m.hint = "over", winner, ""
        if winner:
            m.wins[winner] = m.wins.get(winner, 0) + 1
        else:
            m.draws += 1
        if winner == m.you:
            m.banner = "you win!"
            self.sounds.play("win")
        elif winner == 0:
            m.banner = "it's a draw"
            self.sounds.play("draw")
        else:
            m.banner = f"{m.seat_names[winner]} wins"
            self.sounds.play("lose")
        outcome = "win" if winner == m.you else "draw" if winner == 0 else "loss"
        if store.record(self.data, m.level, outcome) and self.data["streak"] >= 2:
            m.hint = f"new best: {self.data['streak']} wins in a row!"
        store.save(self.data)

    def next_round(self):
        m = self.match
        m.round += 1
        self.begin_round()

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
        self.now += dt                       # an online match goes on while paused: other people are playing
        if online:
            self.update_online_match(dt)
            return
        if m.phase == "count":
            m.count -= dt
            if m.count <= 0:
                m.phase = "play"
                self.sounds.play("click")
        elif m.phase == "play":
            me_alive = m.state["snakes"]["1"]["alive"]
            m.acc += dt * (1 if me_alive else 2)           # once you crash, the rest plays out faster
            m.clock -= dt * (1 if me_alive else 2)
            bots = [(str(k), m.level) for k in range(2, m.players + 1)]
            while m.acc >= logic.TICK and m.phase == "play":
                m.acc -= logic.TICK
                self.tick(bots)
                w = logic.winner(m.state, time_up=m.clock <= 0)
                if w is not None:
                    self.finish_round(w)

    # ---------------------------------------------------------- input

    def active_buttons(self):
        if self.scene == "play":
            if self.paused:
                return self.pause_buttons
            m = self.match
            return self.over_buttons if m and m.mode == "online" and m.phase == "over" else []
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
        elif event.type == pg.MOUSEBUTTONUP and event.button == 1:
            self.release(self.screen.to_canvas(event.pos))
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
        if self.drag_from and self.scene == "play":
            d = swipe(self.drag_from, pos)
            if d:
                self.steer(d)
                self.drag_from = pos

    def click(self, pos):
        if self.fields and not WEB and self.fields.click(pos):
            return
        if self.fields and not WEB:
            self.fields.focus = None
        for button in self.active_buttons():
            if button.rect.collidepoint(pos):
                self.press(button)
                return
        if self.scene != "play" or self.paused:
            return
        m = self.match
        if math.dist(pos, (300, 50)) < 28:
            self.paused, self.focus = True, 0
        elif m.phase == "over" and m.mode != "online":
            self.next_round()
        elif pad_at(pos):
            self.steer(pad_at(pos))
        elif BOARD.inflate(40, 40).collidepoint(pos):
            self.drag_from = pos

    def release(self, pos):
        self.drag_from = None

    def key(self, key):
        buttons = self.active_buttons()
        if buttons:
            if key in (pg.K_UP, pg.K_LEFT):
                self.focus = (self.focus - 1) % len(buttons)
                self.sounds.play("hover")
            elif key in (pg.K_DOWN, pg.K_RIGHT, pg.K_TAB):
                self.focus = (self.focus + 1) % len(buttons)
                self.sounds.play("hover")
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
        if key in (pg.K_ESCAPE, pg.K_p):
            self.paused, self.focus = True, 0
        elif m.phase == "over" and key in OK_KEYS and m.mode != "online":
            self.next_round()
        elif key in ARROWS:
            self.steer(ARROWS[key])

    # ---------------------------------------------------------- drawing

    def blit_text(self, words, size, center, color=PEN, kind="hand"):
        surf = look.text(words, size, color, kind)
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
            button.draw(c, k == self.focus, self.arrow)
        shake = (0, 0)
        if self.shake:
            shake = (self.rng.uniform(-3, 3), self.rng.uniform(-3, 3))
        self.screen.present(c, shake)

    def draw_page(self):
        scene = self.scene
        if scene == "menu":
            for k, (x, y) in enumerate([(9, 4), (10, 4), (11, 4), (12, 4), (13, 4), (13, 5), (14, 5)]):
                look.cell(self.canvas, x * CELL, y * CELL, "solid")
            look.food(self.canvas, 17 * CELL, 5 * CELL, self.now)
            self.blit_text("SNAKE", 96, (300, 170), kind="title")
            self.blit_text("for up to four", 26, (300, 236), PENCIL)
            self.blit_text(self._record_line(), 20, (300, 704), PENCIL)
        elif scene == "levels":
            self.blit_text("pick your rival", 52, (300, 110), kind="title")
            self.blit_text("one computer snake", 24, (300, 252), PENCIL)
        elif scene == "settings":
            self.blit_text("settings", 60, (300, 130), kind="title")
            best = self.data["best_streak"]
            if best:
                self.blit_text(f"best win streak: {best}", 22, (300, 470), PENCIL)
        elif scene == "howto":
            self.blit_text("how to play", 56, (300, 84), kind="title")
            y = 146
            for para in HOW_TO:
                for line in look.wrap(para, 22, 500):
                    self.blit_text(line, 22, (300, y))
                    y += 26
                y += 12
        elif scene == "credits":
            self.blit_text("credits", 60, (300, 110), kind="title")
            y = 200
            for words, size, color, kind in CREDITS:
                if words:
                    self.blit_text(words, size, (300, y), color, kind)
                y += size + 18

    def _record_line(self):
        totals = {o: sum(row[o] for row in self.data["record"].values()) for o in store.OUTCOMES}
        if not any(totals.values()):
            return "no rounds played yet"
        return f"vs computer: {totals['win']} won {totals['draw']} drawn {totals['loss']} lost"

    def draw_match(self):
        m = self.match
        if m.mode == "online":
            self.draw_online_header()
        else:
            self.draw_header()
        self.draw_board()
        if m.phase != "over":
            self.draw_pad()
        if m.mode == "online":
            self.draw_online_footer()
        else:
            self.draw_footer()
        if self.paused:
            self.canvas.blit(self.dim, (0, 0))
            self.blit_text("paused", 72, (300, 230), kind="title")
            if m.mode == "online":
                self.blit_text("the others keep playing", 24, (300, 290), PENCIL)

    def draw_board(self):
        c, m = self.canvas, self.match
        c.blit(self.board_frame, (0, 0))
        st = m.state
        if not st:
            return
        for fx, fy in st["food"]:
            look.food(c, BOARD.left + fx * CELL, BOARD.top + fy * CELL, self.now)
        for seat, s in st["snakes"].items():
            color = PEN if s["alive"] else look.mix(PAPER, PEN, 0.28)
            for x, y in s["body"]:
                if 0 <= x < st["size"] and 0 <= y < st["size"]:
                    look.cell(c, BOARD.left + x * CELL, BOARD.top + y * CELL, m.pattern(seat), color=color)
            hx, hy = s["body"][0]
            if s["alive"] and 0 <= hx < st["size"] and 0 <= hy < st["size"]:
                cx, cy = BOARD.left + hx * CELL + CELL // 2, BOARD.top + hy * CELL + CELL // 2
                dx, dy = s["dir"]
                for side in (-1, 1):
                    ex, ey = cx + dx * 4 + dy * side * 4, cy + dy * 4 - dx * side * 4
                    pg.draw.rect(c, PAPER, (ex - 2, ey - 2, 4, 4))
                    pg.draw.rect(c, PEN, (ex - 1, ey - 1, 2, 2))
            if seat == str(m.you) and m.phase == "count":
                pg.draw.rect(c, PEN, (BOARD.left + hx * CELL - 4, BOARD.top + hy * CELL - 4, CELL + 8, CELL + 8), 2)
        if m.phase == "count" and m.count > 0:
            self.blit_text(str(math.ceil(m.count)), 120, BOARD.center, PEN, "title")
            self.blit_text("you are the boxed snake", 22, (300, BOARD.centery + 80), PEN)

    def draw_pad(self):
        c = self.canvas
        for name, (center, (dx, dy)) in PAD.items():
            r = pad_rect(name)
            pg.draw.rect(c, PEN, r, 3)
            x, y = r.center
            pts = [(x + dx * 10, y + dy * 10), (x - dx * 6 + dy * 9, y - dy * 6 + dx * 9),
                   (x - dx * 6 - dy * 9, y - dy * 6 - dx * 9)]
            pg.draw.polygon(c, PEN, pts)

    def draw_header(self):
        m = self.match
        chips = []
        for k in range(1, m.players + 1):
            s = m.state["snakes"][str(k)]
            sub = f"{len(s['body'])} long" + (f"  won {m.wins[k]}" if m.wins.get(k) else "")
            chips.append((k, m.seat_names[k], sub, not s["alive"]))
        self.draw_chips(chips)
        self.canvas.blit(self.pause_icon, (276, 26))
        self.blit_text(f"round {m.round}", 22, (80, 50), PENCIL)
        self.draw_clock(m.clock)

    def draw_clock(self, seconds):
        left = max(0, math.ceil(seconds))
        self.blit_text(f"{left // 60}:{left % 60:02d}", 30, (526, 50), RED if left <= 10 else PEN, "title")

    def draw_chips(self, chips):
        """One name per player along the top: their pattern, their name, crossed out once they crash."""
        c, m = self.canvas, self.match
        width = (W - 40) // len(chips)
        for k, (seat, name, sub, out) in enumerate(chips):
            cx = 20 + width * k + width // 2
            sw = self.swatch[m.pattern(seat)]
            sw.set_alpha(90 if out else 255)
            c.blit(sw, sw.get_rect(center=(cx, 98)))
            color = PENCIL if out else PEN
            size = 30
            label = look.text(name, size, color, "title")
            while label.get_width() > width - 10 and size > 14:
                size -= 2
                label = look.text(name, size, color, "title")
            rect = label.get_rect(center=(cx, 130))
            c.blit(label, rect)
            if out:
                pg.draw.line(c, PEN, (rect.left, rect.centery), (rect.right, rect.centery), 2)
            self.blit_text(sub, 18, (cx, 154), PENCIL)

    def draw_banner(self, big, small, note=""):
        box = pg.Rect(0, 0, 440, 150 if note else 120)
        box.center = BOARD.center
        pg.draw.rect(self.canvas, PAPER, box)
        pg.draw.rect(self.canvas, PEN, box, 4)
        self.blit_text(big, 52, (300, box.top + 42), PEN, "title")
        self.blit_text(small, 22, (300, box.top + 88), PENCIL)
        if note:
            self.blit_text(note, 20, (300, box.top + 120), PEN)

    def draw_footer(self):
        m = self.match
        if m.phase == "over":
            self.draw_banner(m.banner, m.hint or "tap or press Enter for the next round")
        elif m.phase == "play" and not m.state["snakes"]["1"]["alive"]:
            self.blit_text("you crashed: watching the rest", 22, (300, BOARD.bottom - 20), PEN)


async def main():
    pg.mixer.pre_init(22050, -16, 2, 512)
    pg.init()
    pg.display.set_caption("Snake")
    pg.display.set_icon(look.icon(64))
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
