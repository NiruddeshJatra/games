"""Snake, pocket LCD edition: the screens, the input and the match itself."""
import asyncio
import math
import random
from pathlib import Path

import pygame as pg

from engine.sound import Mixer

from . import campaign, logic, look, store
from .endcard import EndCardMixin, new_tally
from .look import ACCENT, CELL, H, INK as PEN, PAPER, PENCIL, RED, W
from .online import ONLINE_SCENES, OnlineMixin
from .ui import ARROWS, BOARD, OK_KEYS, PAD, WEB, Button, Screen, pad_at, pad_rect, star, swipe

LEVELS = [("easy", "Easy", "wanders off now and then"),
          ("medium", "Medium", "heads straight for the food"),
          ("hard", "Hard", "never boxes itself in")]
HOW_TO = ["Steer your snake to the food. Every bite makes it longer.",
          "Campaign: eat enough food to clear each of 10 levels. Stars for clearing it, for beating "
          "the par time, and for also catching every blinking bonus. From level 4, pills shorten you.",
          "Practice: no edges to hit - they lead round to the other side.",
          "Hit a wall, yourself or another snake and you crash. Two heads meeting both crash.",
          "Last snake moving wins the round. After a minute the walls close in; after 2 minutes the "
          "longest snake still moving wins.",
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


SPEEDS = {"slow": 1.4, "classic": 1.0, "fast": 0.75}   # step time vs computer and in practice

# a tap that started the game reaches it in its first moment; one made during loading never does
START_TAP = 1.0


class Match:
    def __init__(self, mode, level, players=2):
        self.mode, self.level, self.players = mode, level, players   # mode: "cpu", "solo" or "online"
        self.state = None
        self.run = None                         # solo: the campaign level being played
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
        self.end, self.tally = None, new_tally()   # the round or match card, and what it counts
        self.play_at = 0.0                      # when the snakes set off

    def cpu_name(self, seat):
        if seat == 1:
            return "you"
        return "computer" if self.players == 2 else f"computer {seat - 1}"

    def pattern(self, seat):
        return logic.PATTERNS[int(seat) - 1]


# ---------------------------------------------------------------- the app
BACK_LABELS = ("back", "main menu", "leave match")   # these sound like going back


class App(OnlineMixin, EndCardMixin):
    def __init__(self):
        self.screen = Screen()
        self.canvas = pg.Surface((W, H))
        self.base = look.background()
        self.data = store.load()
        self.sounds = Mixer.create(Path(__file__).parent / "sounds", self.data["volumes"], self.data["sound"])
        self.sounds.music_on = self.data["music"]
        self.hovering = False
        self.rng = random.Random()
        self.running, self.paused = True, False
        self.now, self.shake, self.flash = 0.0, 0.0, 0.0
        self.burst = []                                 # stars flying after a cleared level: [x, y, vx, vy, life]
        self.ghosts, self.ghost_key, self.last_cells = [], None, set()   # the LCD's afterimage of moving snakes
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
        self.no_arrow = pg.Surface((1, 1), pg.SRCALPHA)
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
        if scene != "play":
            self.sounds.music("menu")
        back = Button("back", (300, 700), lambda: self.go("menu"), size=(200, 52), seed=9)
        if scene in ONLINE_SCENES:
            self.buttons = self.online_buttons(scene)
        elif scene == "menu":
            items = [("campaign", lambda: self.go("campaign")),
                     ("practice", lambda: self.start("practice")),
                     ("play vs computer", lambda: self.go("levels")),
                     ("play online", self.open_online),
                     ("leaderboard", lambda: self.go("leaderboard")),
                     ("how to play", lambda: self.go("howto")),
                     ("settings", lambda: self.go("settings")),
                     ("credits", lambda: self.go("credits"))]
            self.buttons = [Button(label, (300, 284 + k * 52), action, size=(330, 42), seed=k + 1)
                            for k, (label, action) in enumerate(items)]
        elif scene == "campaign":
            self.buttons = [Button(str(k + 1), (175 + (k % 2) * 250, 214 + (k // 2) * 92),
                                   lambda k=k: self.open_level(k), size=(230, 76),
                                   sub=campaign.LEVELS[k]["name"], seed=60 + k)
                            for k in range(len(campaign.LEVELS))]
            self.buttons.append(back)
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
            self.buttons = [Button(self._sound_label(), (300, 230), self.toggle_sound, seed=31),
                            Button(self._music_label(), (300, 305), self.toggle_music, seed=34),
                            Button(f"speed: {self.speed()}", (300, 380), self.cycle_speed, seed=33),
                            Button("reset my record", (300, 455), self.reset_record, seed=32), back]
        elif scene in ("howto", "credits"):
            self.buttons = [back]
        else:
            self.buttons = []

    def open_level(self, k):
        if store.unlocked(self.data, ORDER, k):
            self.start("solo", k)
        else:
            self.message = f"clear level {k} first"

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
        count = 1 if mode in ("solo", "practice") else 2 if mode == "cpu" else players or self.players   # vs computer: one-on-one
        self.match = Match(mode, level, count)
        self.paused, self.confirm_leave = False, False
        if mode == "online":
            self.pause_buttons = [Button("resume", (300, 350), self.resume, seed=41),
                                  Button("leave match", (300, 430), self.leave_match, size=(420, 58), seed=44)]
        else:
            self.pause_buttons = [Button("resume", (300, 350), self.resume, seed=41),
                                  Button({"solo": "restart level", "practice": "start over"}.get(mode, "restart match"),
                                         (300, 430),
                                         lambda: self.start(mode, level, players), seed=42),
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

    def speed(self):
        speed = self.data["options"].get("speed")
        return speed if speed in SPEEDS else "classic"

    def step_time(self):
        return logic.TICK * SPEEDS[self.speed()]

    def cycle_speed(self):
        names = list(SPEEDS)
        self.data["options"]["speed"] = names[(names.index(self.speed()) + 1) % len(names)]
        store.save(self.data)
        self.buttons[2].label = f"speed: {self.speed()}"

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
            self.buttons[3].label = "tap again to erase it"
            return
        sound, music, speed = self.data["sound"], self.data["music"], self.speed()
        self.data = store.defaults()
        self.data["sound"], self.data["music"] = sound, music
        self.data["options"]["speed"] = speed
        store.save(self.data)
        self.confirm_reset = False
        self.buttons[3].label = "record erased"

    # ---------------------------------------------------------- a match

    def begin_round(self):
        m = self.match
        self.sounds.music("play")
        if m.mode == "solo":
            m.run = campaign.Run(m.level, self.rng)
            m.state = m.run.state
        elif m.mode == "practice":
            m.state = logic.new_game(1, self.rng, wrap=True)
        else:
            m.state = logic.new_game(m.players, self.rng)
        m.phase, m.count, m.clock, m.acc, m.result = "count", 3.0, logic.TIME_LIMIT, 0.0, None
        m.end, m.tally = None, new_tally()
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
        crushed = logic.close_in(st, logic.TIME_LIMIT - m.clock, self.rng)
        dead = logic.step(st, self.rng)
        self.react(before, sorted(set(dead) | set(crushed)))

    def react(self, before, dead):
        m = self.match
        me = str(m.you)
        self.note_growth(before, dead, logic.TIME_LIMIT - m.clock)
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
        seats = list(range(1, m.players + 1))
        gold = self.longest_gold()
        self.make_card(m.banner, "win" if winner == m.you else "lose" if winner else "draw",
                       [("next round", self.next_round)], score=[m.wins.get(k, 0) for k in seats],
                       gained=seats.index(winner) if winner else None, gold=gold or m.hint,
                       stats=self.snake_stats(seconds=logic.TIME_LIMIT - m.clock), lines=[m.hint] if gold and m.hint else [])

    def next_round(self):
        m = self.match
        if m.mode == "solo" and m.run.done == "clear":
            if m.level + 1 < len(campaign.LEVELS):
                self.start("solo", m.level + 1)
            else:
                self.paused, self.match = False, None
                self.go("campaign")
            return
        m.round += 1
        self.begin_round()

    def play_solo(self, dt):
        """A campaign level: the run moves the snake; here it gets its sounds and its ending."""
        m = self.match
        for event in m.run.update(dt, self.rng):
            if event in ("eat", "bonus", "shrink"):
                self.sounds.play("eat")
            elif event == "crash":
                self.sounds.play("lose")
                self.shake, self.flash = 0.35, 0.25
                vibrate(180)
        if m.run.done:
            self.finish_level()

    def play_practice(self, dt):
        """Endless and wrapping: it ends only when the snake runs into itself."""
        m = self.match
        s = m.state["snakes"]["1"]
        m.acc += dt
        while m.acc >= self.step_time() and m.phase == "play":
            m.acc -= self.step_time()
            grown = len(s["body"]) + s["grow"]
            dead = logic.step(m.state, self.rng)
            self.note_growth({"1": grown}, dead, self.now - m.play_at)
            if dead:
                self.sounds.play("lose")
                self.shake, self.flash = 0.35, 0.25
                vibrate(180)
                self.finish_practice()
            elif len(s["body"]) + s["grow"] > grown:
                self.sounds.play("eat")

    def finish_practice(self):
        m = self.match
        m.phase, m.banner = "over", "crashed"
        gold = self.longest_gold("practice_best")
        self.make_card(m.banner, "lose", [("go again", self.next_round)], stats=self.snake_stats(), gold=gold,
                       lines=[] if gold else [f"your longest is {self.data['options']['practice_best']}"])

    def finish_level(self):
        m, run = self.match, self.match.run
        m.phase, m.hint = "over", ""
        m.tally.update(longest=len(m.state["snakes"]["1"]["body"]) + m.state["snakes"]["1"]["grow"], time=run.elapsed)
        food = f"{run.eaten} of {run.goal}"
        if run.done == "crash":
            m.banner = "crashed"
            m.tally["crash"] = logic.crash(m.state, "1", m.seat_names)
            self.make_card(m.banner, "lose", [("try again", self.next_round)], stats=self.snake_stats(food))
            self.sounds.music("lose")
            return
        stars = run.stars()
        m.banner = "level clear!"
        better = store.award(self.data, ORDER[m.level], stars)
        store.save(self.data)
        self.sounds.play("win")
        self.sounds.music("win")
        last = m.level + 1 == len(campaign.LEVELS)
        lines = ["a new best"] * bool(better) + ["that was the last level"] * last
        bonuses = ("bonuses", f"{run.bonus_got} of {run.bonus_shown}")
        self.make_card(m.banner, "win", [("done" if last else "next level", self.next_round)], stars=stars,
                       stats=self.snake_stats(food)[:3] + [bonuses], lines=lines)
        for k in range(28):
            angle = k * math.tau / 28
            speed = self.rng.uniform(120, 260)
            self.burst.append([300.0, float(BOARD.centery), math.cos(angle) * speed,
                               math.sin(angle) * speed - 80, self.rng.uniform(0.7, 1.2)])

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
        self.flash = max(0.0, self.flash - dt)
        for p in self.burst:
            p[0] += p[2] * dt
            p[1] += p[3] * dt
            p[3] += 300 * dt                         # they fall back down
            p[4] -= dt
        self.burst = [p for p in self.burst if p[4] > 0]
        self.update_online(dt)
        m = self.match
        online = self.scene == "play" and m is not None and m.mode == "online"
        if self.scene != "play" or m is None or (self.paused and not online):
            return
        self.now += dt                       # an online match goes on while paused: other people are playing
        if m.end:
            m.end.update(dt)
        if online:
            self.update_online_match(dt)
            return
        if m.phase == "count":
            m.count -= dt
            if m.count <= 0:
                m.phase, m.play_at = "play", self.now
                self.sounds.play("click")
        elif m.phase == "play" and m.mode == "solo":
            self.play_solo(dt)
        elif m.phase == "play" and m.mode == "practice":
            self.play_practice(dt)
        elif m.phase == "play":
            me_alive = m.state["snakes"]["1"]["alive"]
            m.acc += dt * (1 if me_alive else 2)           # once you crash, the rest plays out faster
            m.clock -= dt * (1 if me_alive else 2)
            bots = [(str(k), m.level) for k in range(2, m.players + 1)]
            while m.acc >= self.step_time() and m.phase == "play":
                m.acc -= self.step_time()
                self.tick(bots)
                w = logic.winner(m.state, time_up=m.clock <= 0)
                if w is not None:
                    self.finish_round(w)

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
                if not self.card_blocks():
                    self.press(button)
                return
        if self.scene != "play" or self.paused:
            return
        if math.dist(pos, (300, 50)) < 28:
            self.paused, self.focus = True, 0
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
        if key in (pg.K_ESCAPE, pg.K_p):
            self.paused, self.focus = True, 0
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
        small = self.scene == "campaign" or self.end_card()               # no room beside these buttons
        arrow = self.no_arrow if small else self.arrow
        for k, button in enumerate(self.active_buttons()):
            button.draw(c, k == self.focus, arrow)
        self.veil_buttons()
        if self.scene == "campaign":
            self.draw_level_marks()
        for x, y, _, _, life in self.burst:
            star(c, (x, y), 9, look.mix(PAPER, PEN, min(1.0, life)))
        if self.flash:
            veil = pg.Surface((W, H), pg.SRCALPHA)
            veil.fill((*PEN, int(150 * self.flash / 0.25)))
            c.blit(veil, (0, 0))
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
        elif scene == "campaign":
            self.blit_text("campaign", 60, (300, 80), kind="title")
            total = sum(self.data["stars"].values())
            self.blit_text(self.message or f"{total} of {3 * len(campaign.LEVELS)} stars", 22, (300, 138),
                           RED if self.message else PENCIL)
        elif scene == "levels":
            self.blit_text("pick your rival", 52, (300, 110), kind="title")
            self.blit_text("one computer snake", 24, (300, 252), PENCIL)
        elif scene == "settings":
            self.blit_text("settings", 60, (300, 130), kind="title")
            best = self.data["best_streak"]
            if best:
                self.blit_text(f"best win streak: {best}", 22, (300, 530), PENCIL)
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

    def draw_level_marks(self):
        """Each level's best stars in its corner, or a padlock while it is closed."""
        c = self.canvas
        for k, button in enumerate(self.buttons[:len(campaign.LEVELS)]):
            r = button.rect
            if not store.unlocked(self.data, ORDER, k):
                body = pg.Rect(r.right - 30, r.top + 14, 18, 14)
                pg.draw.arc(c, PENCIL, (body.left + 3, body.top - 9, 12, 16), 0, math.pi, 2)
                pg.draw.rect(c, PENCIL, body)
                continue
            got = self.data["stars"].get(ORDER[k], 0)
            for i in range(3):
                star(c, (r.right - 20 - (2 - i) * 18, r.top + 16), 7, PEN if i < got else PENCIL, filled=i < got)

    def _record_line(self):
        totals = {o: sum(row[o] for row in self.data["record"].values()) for o in store.OUTCOMES}
        if not any(totals.values()):
            return "no rounds played yet"
        return f"vs computer: {totals['win']} won {totals['draw']} drawn {totals['loss']} lost"

    def draw_match(self):
        m = self.match
        if m.mode == "online":
            self.draw_online_header()
        elif m.mode == "solo":
            self.draw_solo_header()
        elif m.mode == "practice":
            self.draw_practice_header()
        else:
            self.draw_header()
        self.draw_board()
        if m.phase != "over":
            self.draw_pad()
        if m.mode == "online":
            self.draw_online_footer()
        else:
            self.draw_footer()
        self.draw_end_card()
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
        self.draw_ghosts(st)
        for wx, wy in logic.walls(st):
            r = pg.Rect(BOARD.left + wx * CELL, BOARD.top + wy * CELL, CELL, CELL)
            pg.draw.rect(c, PENCIL, r)
            pg.draw.rect(c, PEN, r, 1)
        run = m.run
        if run and run.bonus and (run.bonus_left > 1.5 or int(self.now * 8) % 2):   # blinks faster as it fades
            bx = BOARD.left + run.bonus[0] * CELL + CELL // 2
            by = BOARD.top + run.bonus[1] * CELL + CELL // 2
            star(c, (bx, by), CELL // 2 + 1, PEN)
        if run and run.pill and (run.pill_left > 2 or int(self.now * 8) % 2):
            px = BOARD.left + run.pill[0] * CELL + CELL // 2
            py = BOARD.top + run.pill[1] * CELL + CELL // 2
            pg.draw.circle(c, PEN, (px, py), CELL // 2 - 1, 2)          # a hollow pill: eat it to shrink
            pg.draw.line(c, PEN, (px - 3, py), (px + 3, py), 2)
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

    def draw_ghosts(self, st):
        """Cells the snakes have just left, still faintly lit, the way an LCD fades."""
        key = (id(self.match), st["tick"])
        if key != self.ghost_key:
            same_match = self.ghost_key is not None and self.ghost_key[0] == key[0]
            self.ghosts = ([self.last_cells] + self.ghosts)[:2] if same_match else []
            self.ghost_key = key
            self.last_cells = {tuple(c) for s in st["snakes"].values() if s["alive"] for c in s["body"]}
        for k, cells in enumerate(self.ghosts):
            color = look.mix(PAPER, PEN, 0.16 if k == 0 else 0.08)
            for x, y in cells - self.last_cells:
                pg.draw.rect(self.canvas, color, (BOARD.left + x * CELL + 1, BOARD.top + y * CELL + 1,
                                                  CELL - 2, CELL - 2))

    def draw_practice_header(self):
        m = self.match
        s = m.state["snakes"]["1"]
        self.canvas.blit(self.pause_icon, (276, 26))
        self.blit_text("practice", 22, (80, 40), PENCIL)
        self.blit_text(f"speed: {self.speed()}", 18, (80, 64), PENCIL)
        self.blit_text(f"best {self.data['options'].get('practice_best', 0)}", 22, (526, 50), PENCIL)
        self.blit_text(f"length {len(s['body']) + s['grow']}", 30, (300, 112), PEN, "title")
        self.blit_text("the edges lead round", 18, (300, 144), PENCIL)

    def draw_solo_header(self):
        m = self.match
        run = m.run
        self.canvas.blit(self.pause_icon, (276, 26))
        self.blit_text(f"level {m.level + 1}", 22, (80, 40), PENCIL)
        self.blit_text(campaign.LEVELS[m.level]["name"], 20, (80, 64), PEN)
        left = math.floor(run.elapsed)
        over = run.elapsed > run.par
        self.blit_text(f"{left // 60}:{left % 60:02d}", 30, (526, 44), RED if over else PEN, "title")
        self.blit_text(f"par {run.par // 60}:{run.par % 60:02d}", 18, (526, 72), PENCIL)
        self.blit_text(f"food {run.eaten} / {run.goal}", 30, (300, 112), PEN, "title")
        if run.bonus:
            self.blit_text(f"bonus! {math.ceil(run.bonus_left)}s", 20, (300, 144), RED)
        elif run.bonus_shown:
            self.blit_text(f"bonus caught {run.bonus_got} / {run.bonus_shown}", 18, (300, 144), PENCIL)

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

    def draw_banner(self, words):
        """The result on the board, until the card slides over it."""
        box = pg.Rect(0, 0, 440, 84)
        box.center = BOARD.center
        pg.draw.rect(self.canvas, PAPER, box)
        pg.draw.rect(self.canvas, PEN, box, 4)
        self.blit_text(words, 52, box.center, PEN, "title")

    def draw_footer(self):
        m = self.match
        if m.phase == "over":
            if not m.end.visible:
                self.draw_banner(m.banner)
        elif m.phase == "play" and not m.state["snakes"]["1"]["alive"]:
            self.blit_text("you crashed: watching the rest", 22, (300, BOARD.bottom - 20), PEN)


ORDER = [str(k + 1) for k in range(len(campaign.LEVELS))]   # campaign levels as the save file names them


def vibrate(ms):
    """A short buzz on phones (browsers that allow it); nothing elsewhere."""
    if WEB:
        try:
            import platform
            platform.window.navigator.vibrate(ms)
        except Exception:      # noqa: BLE001 (no vibration is fine)
            pass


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
