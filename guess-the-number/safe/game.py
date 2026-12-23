"""Guess the Number, safe-cracker edition: the screens, the input and the match itself."""
import asyncio
import math
import random
from pathlib import Path

import pygame as pg

from engine import roundcard as rc
from engine.sound import Mixer

from . import logic, look, store, vault
from .duelscreen import CHARACTERS, DuelMixin
from .endcard import EndCardMixin, round_entry
from .look import ACCENT, BRASS, BRASS_DARK, GREEN, H, INK as PEN, PAPER, PENCIL, RED, STEEL, W
from .online import ONLINE_SCENES, OnlineMixin
from .ui import COLOR, DIAL, KEYS, OK_KEYS, RADIUS, WEB, Button, Screen, key_at, key_rect, number_at, star

LEVELS = [("easy", "Easy", "spins the dial at random"),
          ("medium", "Medium", "splits the range, roughly"),
          ("hard", "Hard", "splits it exactly every time")]
HOW_TO = ["The vault: ten code locks to crack on your own. Each guess gets a gold for every right "
          "digit in the right place and a silver for every right digit in the wrong place. "
          "Crack it before the tries run out; fewer tries, more stars.",
          "Safecracker Duel, against a character or online: both hide a code and crack the other's "
          "at the same time. Seven moves, a few questions, one trick. The ? in the game explains it.",
          "Classic: the safe hides a number from 1 to 100. Take turns guessing it. After every "
          "guess the dial tells everyone: higher or lower. The lit numbers on the ring are the ones "
          "still possible, and every guess must be one of them.",
          "Whoever cracks the safe wins the round. First to 3 rounds wins the match. "
          "Each round the next player starts.",
          "Play Online: 2 to 4 players, ratings, 20 seconds a guess, 25 a duel turn. Too slow skips "
          "your turn; three in a row, or leaving, and you are out.",
          "Type a number with the keypad or the keyboard, or tap the ring, then OK. "
          "Up and down arrows nudge it. Esc pauses."]
CREDITS = [("Guess the Number, safe-cracker edition", 30, PEN, "title"),
           ("made by niruddeshjatra", 24, PEN, "hand"),
           ("", 12, PENCIL, "hand"),
           ("font: pygame's own sans", 22, PENCIL, "hand"),
           ("sounds: ElevenLabs, and Kenney (CC0)", 22, PENCIL, "hand"),
           ("", 12, PENCIL, "hand"),
           ("more games at niruddeshjatra.space/games", 22, ACCENT, "hand")]
WORDS = {"up": "higher", "down": "lower", "hit": "cracked!"}
VAULT_ORDER = [str(k + 1) for k in range(len(vault.LEVELS))]   # locks as the save file names them
GOLD, SILVER = (255, 198, 64), (200, 208, 218)


# a tap that started the game reaches it in its first moment; one made during loading never does
START_TAP = 1.0


class Match:
    def __init__(self, mode, level, players=2):
        self.mode, self.level, self.players = mode, level, players   # mode: "cpu", "duel" or "online"
        self.state = logic.new_state(players)
        self.secret = None
        self.you = 1
        self.turn = 1
        self.entry = ""                          # the number being typed
        self.phase = "intro"                     # intro, play, cpu, anim, cracked, over (online: live)
        self.wait_until = 0.0
        self.needle, self.needle_from, self.needle_to, self.needle_at = 100.0, 100.0, 100.0, 0.0
        self.flash, self.flash_color, self.flash_until = "", PEN, 0.0
        self.pending = None                      # a computer match: the move being shown
        self.banner, self.hint, self.note = "", "", ""
        self.seat_names = {k: self.cpu_name(k) for k in range(1, players + 1)}
        self.duel = False                         # a Safecracker Duel, whoever it is against
        self.page = self.run = None               # the vault: this lock, and how cracking it is going
        self.clock_left = 0.0                     # the vault: seconds left for this guess
        self.end = None                           # the round or match card, while one is up
        self.rounds, self.round_at = [], None     # each cracked safe, for the card; when this one began

    def cpu_name(self, seat):
        if seat == 1:
            return "you"
        return "computer" if self.players == 2 else f"computer {seat - 1}"

    def colour(self, seat):
        return COLOR[self.state["marks"][str(seat)]]


# ---------------------------------------------------------------- the app
BACK_LABELS = ("back", "main menu", "leave match")   # these sound like going back


class App(OnlineMixin, DuelMixin, EndCardMixin):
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
        self.now, self.shake = 0.0, 0.0
        self.match = None
        self.confirm_reset = False
        self.players = 2                                # 2, 3 or 4, chosen before a match
        self.over_buttons = []
        self.key_down, self.key_down_until = None, 0.0
        self.first_tap = START_TAP if WEB else 0.0
        self.init_online()
        self._make_art()
        self.go("menu")

    def _make_art(self):
        self.no_arrow = pg.Surface((1, 1), pg.SRCALPHA)     # the card's buttons have no room for one
        self.arrow = pg.Surface((46, 40), pg.SRCALPHA)
        pg.draw.polygon(self.arrow, ACCENT, [(8, 8), (38, 20), (8, 32)])
        self.pause_icon = pg.Surface((48, 48), pg.SRCALPHA)
        pg.draw.circle(self.pause_icon, PENCIL, (24, 24), 19, 3)
        pg.draw.rect(self.pause_icon, PENCIL, (17, 15, 5, 18))
        pg.draw.rect(self.pause_icon, PENCIL, (27, 15, 5, 18))
        self.face = look.dial_face(RADIUS)
        c = self.face.get_width() // 2
        for k in range(10, 101, 10):
            a = look.tick_angle(k)
            label = look.text(str(k), 20, BRASS_DARK, "title")
            self.face.blit(label, label.get_rect(center=(c + math.cos(a) * (RADIUS - 44),
                                                         c + math.sin(a) * (RADIUS - 44))))
        self.menu_dial = pg.transform.smoothscale(self.face, (190, 190))
        self.keycaps = {}
        for k, label in enumerate(KEYS):
            r = key_rect(k)
            for state in ("up", "down", "off"):
                surf = pg.Surface(r.size, pg.SRCALPHA)
                fill = {"up": STEEL, "down": BRASS_DARK, "off": look.mix(STEEL, PAPER, 0.6)}[state]
                pg.draw.rect(surf, look.mix(fill, (0, 0, 0), 0.45), (0, 3, r.w, r.h - 3), border_radius=9)
                pg.draw.rect(surf, fill, (0, 0, r.w, r.h - 3), border_radius=9)
                color = (ACCENT if label == "ok" else PEN) if state != "off" else PENCIL
                words = {"del": "<", "ok": "OK"}.get(label, label)
                t = look.text(words, 30, color, "title")
                surf.blit(t, t.get_rect(center=(r.w // 2, (r.h - 3) // 2)))
                self.keycaps[label, state] = surf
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
        back = Button("back", (300, 700), lambda: self.go("menu"), size=(200, 52), seed=9)
        if scene in ONLINE_SCENES:
            self.buttons = self.online_buttons(scene)
        elif scene == "menu":
            items = [("the vault", lambda: self.go("vault")),
                     ("play vs computer", lambda: self.go("levels")),
                     ("play online", self.open_online),
                     ("leaderboard", lambda: self.go("leaderboard")),
                     ("how to play", lambda: self.go("howto")),
                     ("settings", lambda: self.go("settings")),
                     ("credits", lambda: self.go("credits"))]
            self.buttons = [Button(label, (300, 344 + k * 54), action, size=(330, 44), seed=k + 1)
                            for k, (label, action) in enumerate(items)]
        elif scene == "vault":
            self.buttons = [Button(str(k + 1), (175 + (k % 2) * 250, 214 + (k // 2) * 92),
                                   lambda k=k: self.open_lock(k), size=(230, 76),
                                   sub=level["name"], seed=60 + k) for k, level in enumerate(vault.LEVELS)]
            self.buttons.append(back)
        elif scene == "levels":
            self.buttons = []
            for k, (who, label, about) in enumerate(CHARACTERS):
                row = self.data["record"][who]
                if any(row.values()):
                    about += f"  ·  {row['win']}-{row['draw']}-{row['loss']}"
                self.buttons.append(Button(label, (300, 268 + k * 98), lambda w=who: self.start("duel", w),
                                           size=(400, 82), sub=about, seed=k + 14))
            self.buttons += [Button("classic: 1 to 100", (300, 580), lambda: self.go("classic"), size=(300, 50), seed=17),
                             back]
        elif scene == "classic":
            self.buttons = []                      # vs computer is always one-on-one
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

    def open_lock(self, k):
        if store.unlocked(self.data, VAULT_ORDER, k):
            self.start("vault", k)
        else:
            self.message = f"crack lock {k} first"

    def player_buttons(self, y, scene):
        """The "2 / 3 / 4 players" choice: three small buttons in a row."""
        def pick(k):
            self.players = k
            self.go(scene)
            self.focus = k - 2
        return [Button(f"{k} players", (300 + (k - 3) * 140, y), lambda k=k: pick(k), size=(128, 46),
                       seed=150 + k, on=k == self.players) for k in (2, 3, 4)]

    def start(self, mode, level=None, players=None):
        count = 2 if mode in ("cpu", "duel") else 1 if mode == "vault" else players or self.players  # vs computer: one-on-one
        self.match = Match(mode, level, count)
        self.paused, self.confirm_leave = False, False
        if mode == "online":
            self.pause_buttons = [Button("resume", (300, 350), self.resume, seed=41),
                                  Button("leave match", (300, 430), self.leave_match, size=(420, 58), seed=44)]
        else:
            self.pause_buttons = [Button("resume", (300, 350), self.resume, seed=41),
                                  Button("restart lock" if mode == "vault" else "restart match", (300, 430),
                                         lambda: self.start(mode, level, players), seed=42),
                                  Button("main menu", (300, 510), self.quit_match, seed=43)]
            self.match.secret = self.rng.randint(logic.LOW, logic.HIGH)
        if mode == "vault":
            m = self.match
            m.page = vault.LEVELS[level]
            m.run = vault.new_run(m.page, self.rng)
        self.go("play")
        self.begin_duel() if mode == "duel" else self.begin_round()

    def quit_match(self):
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

    def begin_round(self):
        m = self.match
        m.turn = m.state["starter"]
        m.end, m.round_at = None, None
        self.sounds.music("play")
        m.entry, m.phase, m.wait_until = "", "intro", self.now + 0.5
        self.turn_needle(100)
        self.sounds.play("clunk")

    def next_turn(self):
        m = self.match
        if m.round_at is None:
            m.round_at = self.now
        if m.mode == "online":
            m.phase = "live"
        elif m.turn == m.you:
            m.phase = "play"
            m.clock_left = m.page["clock"] if m.page else 0.0
        else:
            m.phase, m.wait_until = "cpu", self.now + self.rng.uniform(0.6, 1.1)

    def turn_needle(self, number):
        m = self.match
        m.needle_from, m.needle_to, m.needle_at = m.needle, float(number), self.now

    def show_guess(self, seat, guess, result):
        """Spin the needle to a guess, then say what the dial said."""
        m = self.match
        self.turn_needle(guess)
        name = m.seat_names.get(seat, "?")
        who = "you" if seat == m.you else name
        if result == "hit":
            m.flash = f"{who} cracked it: {guess}!"
        else:
            m.flash = f"{who}: {guess}, {WORDS[result]}"
        m.flash_color = m.colour(seat) if result != "hit" else ACCENT
        m.flash_until = self.now + (2.6 if result == "hit" else 2.0)

    def submit_code(self):
        """The vault: a whole code, gold and silver back."""
        m = self.match
        digits = m.page["digits"]
        if len(m.entry) < digits:
            m.note = f"the code has {digits} digits"
            self.sounds.play("draw")
            return
        gold, silver = vault.guess(m.run, m.page, m.entry)
        m.flash = (f"{m.entry}: cracked!" if m.run["cracked"]
                   else f"{m.entry}: {gold} gold, {silver} silver")
        m.flash_color, m.flash_until = ACCENT if m.run["cracked"] else PEN, self.now + 2.4
        m.entry = ""
        self.sounds.play("clunk")
        m.phase, m.wait_until = "anim", self.now + 0.5

    def after_code(self):
        m = self.match
        if vault.over(m.run, m.page):
            self.finish_lock()
        else:
            self.next_turn()

    def finish_lock(self):
        m = self.match
        m.phase, m.state = "over", dict(m.state, reveal={"secret": m.run["secret"]})
        best = max((gold for code, gold, _ in m.run["log"] if code), default=0)
        stats = [("tries", f"{m.run['used']} of {m.page['tries']}"), ("time", rc.clock(self.now - m.round_at)),
                 ("3 stars in", str(m.page["par"])), ("best guess", f"{best} gold")]
        lines = [f"the code was {m.run['secret']}"]
        if not m.run["cracked"]:
            m.banner = "out of tries"
            self.sounds.play("lose")
            self.make_card(m.banner, "lose", [("try again", self.next_lock)], stats=stats, lines=lines)
            self.sounds.music("lose")
            return
        stars = vault.stars(m.run["used"], m.page)
        better = store.award(self.data, VAULT_ORDER[m.level], stars)
        store.save(self.data)
        m.banner = "cracked it!"
        last = m.level + 1 == len(vault.LEVELS)
        self.make_card(m.banner, "win", [("done" if last else "next lock", self.next_lock)], stars=stars, stats=stats,
                       lines=lines + (["the vault is open!"] if last else ["a new best"] if better else []))
        self.sounds.play("win")
        self.sounds.music("win")
        self.shake = 0.25

    def next_lock(self):
        m = self.match
        if not m.run["cracked"]:
            self.start("vault", m.level)
        elif m.level + 1 < len(vault.LEVELS):
            self.start("vault", m.level + 1)
        else:
            self.quit_match()
            self.go("vault")

    def submit(self):
        m = self.match
        if m.phase != "play" or not m.entry:
            return
        if m.mode == "vault":
            self.submit_code()
            return
        guess = int(m.entry)
        lo, hi = m.state["lo"], m.state["hi"]
        if not lo <= guess <= hi:
            m.note, m.entry = f"it's between {lo} and {hi}", ""
            self.sounds.play("draw")
            return
        m.note = ""
        if m.mode == "online":
            self.guess_online(guess)
        else:
            self.place(m.you, guess)

    def place(self, seat, guess):
        m = self.match
        out = logic.apply(m.state, m.secret, seat, guess)
        m.pending = (seat, guess, out)
        m.entry = ""
        result = out["state"]["log"][-1]["r"] if out["state"]["log"] else "hit"
        self.show_guess(seat, guess, result)
        m.phase, m.wait_until = "anim", self.now + 0.7

    def after_place(self):
        m = self.match
        if m.mode == "vault":
            self.after_code()
            return
        seat, guess, out = m.pending
        m.pending = None
        m.state = out["state"]
        if out["result"] or out["newround"]:
            m.rounds.append(round_entry(m.state["reveal"]["log"], self.now - m.round_at))
        if out["result"]:
            self.finish_match(out["result"])
        elif out["newround"]:
            self.sounds.play("win" if seat == m.you else "lose")
            self.shake = 0.2
            m.phase = "cracked"
            self.round_card(seat, guess, m.rounds, self.new_round)
        else:
            self.sounds.play("clunk")
            m.turn = m.turn % m.players + 1
            self.next_turn()

    def new_round(self):
        m = self.match
        m.state = dict(m.state, starter=logic.next_starter(m.state, m.players))
        m.secret = self.rng.randint(logic.LOW, logic.HIGH)
        self.begin_round()

    def finish_match(self, winner):
        m = self.match
        m.phase, m.hint = "over", ""
        if winner == m.you:
            m.banner = "you cracked it!"
            self.sounds.play("win")
            self.shake = 0.25
        else:
            m.banner = f"{m.seat_names[winner]} wins the match"
            self.sounds.play("lose")
        outcome = "win" if winner == m.you else "loss"
        if store.record(self.data, m.level, outcome) and self.data["streak"] >= 2:
            m.hint = f"new best: {self.data['streak']} wins in a row!"
        store.save(self.data)
        gold = self.crack_gold(m.rounds[-1]) or m.hint
        self.match_card("win" if winner == m.you else "lose", winner, m.rounds,
                        [("new match", lambda: self.start("cpu", m.level, m.players)), ("menu", self.quit_match)],
                        gold=gold, lines=[f"the last safe opened on {m.state['reveal']['secret']}"])

    def press_button(self, button):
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
        self.now += dt                       # an online match goes on while paused: the clock is real
        self.update_needle()
        if m.end:
            m.end.update(dt)
        if online:
            self.update_duel_online() if m.duel else self.update_online_match()
        elif m.duel:
            self.update_duel(dt)
        elif m.phase == "intro" and self.now >= m.wait_until:
            self.next_turn()
        elif m.phase == "anim" and self.now >= m.wait_until:
            self.after_place()
        elif m.phase == "play" and m.clock_left:
            m.clock_left = max(0.0, m.clock_left - dt)
            if not m.clock_left:                           # out of time: the try is spent
                vault.too_slow(m.run)
                m.entry, m.note = "", ""
                m.flash, m.flash_color, m.flash_until = "too slow! a try is gone", RED, self.now + 2.0
                self.sounds.play("draw")
                self.after_code()
        elif m.phase == "cpu" and self.now >= m.wait_until:
            self.place(m.turn, logic.bot_guess(m.state, m.level, self.rng))

    def update_needle(self):
        m = self.match
        t = min(1.0, (self.now - m.needle_at) / 0.6)
        ease = 1 - (1 - t) ** 3
        before = int(m.needle)
        m.needle = m.needle_from + (m.needle_to - m.needle_from) * ease
        if int(m.needle) // 4 != before // 4 and t < 1:
            self.sounds.play("tick")

    # ---------------------------------------------------------- input

    def active_buttons(self):
        if self.scene == "play":
            if self.paused:
                return self.pause_buttons
            return self.duel_menu() or self.card_buttons()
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

    def press(self, label):
        """A keypad key, from a tap or the keyboard."""
        m = self.match
        if m.phase != "play":
            return
        self.key_down, self.key_down_until = label, self.now + 0.12
        self.sounds.play("tick")
        m.note = ""
        if m.duel:
            self.duel_press(label)
            return
        if m.mode == "vault":
            if label == "ok":
                self.submit()
            elif label == "del":
                m.entry = m.entry[:-1]
            elif label == "0" and not m.entry:
                m.note = "codes never start with 0"
            elif len(m.entry) < m.page["digits"]:
                m.entry += label
            return
        if label == "ok":
            self.submit()
        elif label == "del":
            m.entry = m.entry[:-1]
        elif len(m.entry) < 3:
            entry = (m.entry + label).lstrip("0")
            if entry and int(entry) <= 100:
                m.entry = entry
        if m.entry:
            self.turn_needle(int(m.entry))

    def nudge(self, step):
        m = self.match
        if m.phase != "play" or m.mode == "vault" or m.duel:
            return
        lo, hi = m.state["lo"], m.state["hi"]
        now = int(m.entry) if m.entry else (lo + hi) // 2 - step
        m.entry = str(max(lo, min(hi, now + step)))
        self.turn_needle(int(m.entry))

    def click(self, pos):
        if self.fields and not WEB and self.fields.click(pos):
            return
        if self.fields and not WEB:
            self.fields.focus = None
        for button in self.active_buttons():
            if button.rect.collidepoint(pos):
                if not self.card_blocks():
                    self.press_button(button)
                return
        if self.scene != "play" or self.paused:
            return
        m = self.match
        if math.dist(pos, (300, 50)) < 28:
            self.paused, self.focus = True, 0
        elif m.duel:
            self.duel_click(pos)
        elif m.phase == "play":
            label = key_at(pos)
            number = None if m.mode == "vault" else number_at(pos)
            if label:
                self.press(label)
            elif number is not None:
                m.entry = str(number)
                self.turn_needle(number)
                self.sounds.play("tick")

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
                self.press_button(buttons[min(self.focus, len(buttons) - 1)])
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
        digits = {getattr(pg, f"K_{d}"): str(d) for d in range(10)}
        digits.update({getattr(pg, f"K_KP{d}"): str(d) for d in range(10)})
        if key in (pg.K_ESCAPE, pg.K_p):
            self.paused, self.focus = True, 0
        elif key in digits:
            self.press(digits[key])
        elif key == pg.K_BACKSPACE:
            self.press("del")
        elif key in OK_KEYS:
            self.press("ok")
        elif key in (pg.K_UP, pg.K_RIGHT):
            self.nudge(1)
        elif key in (pg.K_DOWN, pg.K_LEFT):
            self.nudge(-1)
        elif key == pg.K_PAGEUP:
            self.nudge(10)
        elif key == pg.K_PAGEDOWN:
            self.nudge(-10)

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
            button.draw(c, k == self.focus, self.no_arrow if self.end_card() else self.arrow)
        self.veil_buttons()
        shake = (0, 0)
        if self.shake:
            shake = (self.rng.uniform(-3, 3), self.rng.uniform(-3, 3))
        self.screen.present(c, shake)

    def draw_page(self):
        scene = self.scene
        if scene == "menu":
            self.canvas.blit(self.menu_dial, self.menu_dial.get_rect(center=(300, 150)))
            pg.draw.circle(self.canvas, PAPER, (300, 150), 34)
            pg.draw.circle(self.canvas, BRASS, (300, 150), 34, 3)
            pg.draw.polygon(self.canvas, RED, [(300, 62), (290, 46), (310, 46)])
            self.blit_text("Guess the Number", 52, (300, 262), kind="title")
            self.blit_text("crack the code, crack the safe", 24, (300, 296), PENCIL)
            self.blit_text(self._record_line(), 20, (300, 712), PENCIL)
        elif scene == "vault":
            self.blit_text("the vault", 56, (300, 82), kind="title")
            total = sum(self.data["stars"].get(k, 0) for k in VAULT_ORDER)
            self.blit_text(self.message or f"{total} of {3 * len(VAULT_ORDER)} stars", 22, (300, 142),
                           RED if self.message else PENCIL)
            self.draw_lock_marks()
        elif scene == "levels":
            self.blit_text("Safecracker Duel", 48, (300, 90), kind="title")
            self.blit_text("hide a code, crack theirs first", 24, (300, 140), PENCIL)
            self.blit_text("pick your opponent", 22, (300, 196), PENCIL)
        elif scene == "classic":
            self.blit_text("classic: 1 to 100", 48, (300, 110), kind="title")
            self.blit_text("one computer cracks against you", 22, (300, 252), PENCIL)
        elif scene == "settings":
            self.blit_text("settings", 56, (300, 130), kind="title")
            best = self.data["best_streak"]
            if best:
                self.blit_text(f"best win streak vs computer: {best}", 22, (300, 500), PENCIL)
        elif scene == "howto":
            self.blit_text("how to play", 56, (300, 90), kind="title")
            for line, y, size in self.howto_lines():
                self.blit_text(line, size, (300, y))
        elif scene == "credits":
            self.blit_text("credits", 56, (300, 110), kind="title")
            y = 200
            for words, size, color, kind in CREDITS:
                if words:
                    self.blit_text(words, size, (300, y), color, kind)
                y += size + 18

    def howto_lines(self):
        """The how-to text as (line, y, size), at the largest size that ends above the back button."""
        for size in range(22, 15, -1):
            y, out = 150, []
            for para in HOW_TO:
                for line in look.wrap(para, size, 500):
                    out.append((line, y, size))
                    y += size + 5
                y += size // 2
            if y - size // 2 < 664:
                return out
        return out

    def draw_lock_marks(self):
        """Each lock's best stars in its corner, or a padlock while it is closed."""
        c = self.canvas
        for k, button in enumerate(self.buttons[:len(VAULT_ORDER)]):
            r = button.rect
            if not store.unlocked(self.data, VAULT_ORDER, k):
                body = pg.Rect(r.right - 30, r.top + 14, 18, 14)
                pg.draw.arc(c, PENCIL, (body.left + 3, body.top - 9, 12, 16), 0, math.pi, 2)
                pg.draw.rect(c, PENCIL, body)
                continue
            got = self.data["stars"].get(VAULT_ORDER[k], 0)
            for i in range(3):
                star(c, (r.right - 20 - (2 - i) * 18, r.top + 16), 7, ACCENT if i < got else PENCIL, i < got)

    def _record_line(self):
        totals = {o: sum(row[o] for row in self.data["record"].values()) for o in store.OUTCOMES}
        if not any(totals.values()):
            return "no safes cracked yet."
        return f"vs computer: {totals['win']} won · {totals['loss']} lost · best streak {self.data['best_streak']}"

    def draw_match(self):
        m = self.match
        if m.duel:
            self.draw_duel()
        else:
            self.draw_number_match()
        if m.mode == "online":
            self.draw_online_footer()
        elif not m.duel:
            self.draw_footer()
        self.draw_end_card()
        if self.paused:
            self.canvas.blit(self.dim, (0, 0))
            self.blit_text("paused", 64, (300, 230), kind="title")
            if m.mode == "online":
                self.blit_text("the clock keeps running", 24, (300, 290), PENCIL)

    def draw_number_match(self):
        """The vault and the classic game: header, dial or log, keypad."""
        m = self.match
        if m.mode == "online":
            self.draw_online_header()
        else:
            self.draw_header()
        if m.page:
            self.draw_code_log()
        else:
            self.draw_dial()
        if m.phase != "over" and not (m.end and m.end.visible):
            self.draw_keypad()

    def draw_dial(self):
        c, m = self.canvas, self.match
        s = m.state
        c.blit(self.face, self.face.get_rect(center=DIAL))
        for k in range(1, 101):                         # the lit ring: numbers still possible
            a = look.tick_angle(k)
            x, y = DIAL[0] + math.cos(a) * (RADIUS + 12), DIAL[1] + math.sin(a) * (RADIUS + 12)
            on = s["lo"] <= k <= s["hi"]
            pg.draw.circle(c, GREEN if on else look.mix(STEEL, PAPER, 0.3), (round(x), round(y)), 3 if on else 2)
        a = look.tick_angle(m.needle)
        tip = (DIAL[0] + math.cos(a) * (RADIUS - 8), DIAL[1] + math.sin(a) * (RADIUS - 8))
        base = (DIAL[0] + math.cos(a) * 56, DIAL[1] + math.sin(a) * 56)
        pg.draw.line(c, look.mix(RED, (0, 0, 0), 0.4), (base[0] + 2, base[1] + 3), (tip[0] + 2, tip[1] + 3), 6)
        pg.draw.line(c, RED, base, tip, 5)
        pg.draw.circle(c, PAPER, DIAL, 60)
        pg.draw.circle(c, BRASS, DIAL, 60, 4)
        if m.entry and m.phase == "play":
            self.blit_text(m.entry, 64, DIAL, ACCENT, "title")
        elif m.phase in ("anim", "cracked", "live") or (m.phase == "play" and not m.entry):
            last = s["log"][-1]["g"] if s["log"] else None
            if m.phase == "cracked" or (m.mode == "online" and self.now < m.flash_until):
                last = int(round(m.needle_to))
            if last is not None and self.now < m.flash_until:
                self.blit_text(str(last), 56, DIAL, PEN, "title")
            else:
                self.blit_text("?", 60, DIAL, PENCIL, "title")
        elif m.phase == "over" and s.get("reveal"):
            self.blit_text(str(s["reveal"]["secret"]), 56, DIAL, ACCENT, "title")
        else:
            self.blit_text("?", 60, DIAL, PENCIL, "title")
        if m.phase != "over":
            words = (f"open between {s['lo']} and {s['hi']}" if s["lo"] < s["hi"]
                     else f"it can only be {s['lo']}")
            self.blit_text(words, 24, (300, 516), PENCIL)

    def code_row(self, y, code, digits, color):
        """One row of digit boxes, centred a little left of the middle."""
        c = self.canvas
        width = 34
        x0 = 250 - digits * width // 2
        for k in range(digits):
            r = pg.Rect(x0 + k * width, y - 14, width - 4, 28)
            pg.draw.rect(c, STEEL, r, border_radius=5)
            if code and k < len(code):
                self.blit_text(code[k], 24, r.center, color, "title")
        return x0 + digits * width

    def draw_code_log(self):
        """Every guess so far with its gold and silver pegs, and the code being typed."""
        c, m = self.canvas, self.match
        digits, y = m.page["digits"], 196
        for n, (code, gold, silver) in enumerate(m.run["log"]):
            self.blit_text(str(n + 1), 18, (64, y), PENCIL)
            if code is None:
                self.blit_text("too slow", 20, (250, y), RED)
            else:
                right = self.code_row(y, code, digits, PEN)
                pegs = [GOLD] * gold + [SILVER] * silver
                for k in range(digits):
                    centre = (right + 22 + k * 18, y)
                    if k < len(pegs):
                        pg.draw.circle(c, pegs[k], centre, 7)
                    else:
                        pg.draw.circle(c, look.mix(STEEL, PAPER, 0.3), centre, 6, 2)
            y += 26
        if m.phase == "over":
            return
        self.code_row(522, m.entry, digits, ACCENT)
        if not m.run["log"]:
            self.blit_text("gold: right digit, right place", 20, (300, 300), GOLD)
            self.blit_text("silver: right digit, wrong place", 20, (300, 330), SILVER)

    def draw_keypad(self):
        m = self.match
        mine = m.phase == "play"
        for k, label in enumerate(KEYS):
            down = label == self.key_down and self.now < self.key_down_until
            state = "down" if down else "up" if mine else "off"
            self.canvas.blit(self.keycaps[label, state], key_rect(k))

    def draw_header(self):
        m = self.match
        if m.page:
            self.canvas.blit(self.pause_icon, (276, 26))
            self.blit_text(f"lock {m.level + 1}", 24, (90, 38), PENCIL, "title")
            self.blit_text(m.page["name"], 18, (90, 62), PENCIL)
            self.blit_text(f"3 stars in {m.page['par']}", 18, (510, 38), PENCIL)
            self.blit_text(f"{m.page['tries']} tries", 18, (510, 62), PENCIL)
            left = m.page["tries"] - m.run["used"]
            for j in range(m.page["tries"]):              # tries left, as lamps
                x = 300 + (j - (m.page["tries"] - 1) / 2) * 22
                pg.draw.circle(self.canvas, GREEN if j < left else look.mix(STEEL, PAPER, 0.2), (round(x), 100), 7)
                pg.draw.circle(self.canvas, BRASS_DARK, (round(x), 100), 7, 2)
            self.blit_text(f"{left} {'try' if left == 1 else 'tries'} left", 22, (300, 130), PEN, "title")
            self.blit_text(m.page["about"], 18, (300, 156), PENCIL)
            return
        live = m.phase in ("play", "cpu", "anim", "intro")
        chips = [(seat, m.seat_names[seat], m.state["wins"][str(seat)], "", False)
                 for seat in range(1, m.players + 1)]
        self.draw_chips(chips, m.turn if live else None)
        self.canvas.blit(self.pause_icon, (276, 26))
        self.blit_text(f"round {m.state['round']}", 22, (80, 50), PENCIL)

    def draw_chips(self, chips, turn):
        """One name per player along the top: their colour, rounds won as lamps, a line under whoever is on turn."""
        c, m = self.canvas, self.match
        width = (W - 40) // len(chips)
        for k, (seat, name, wins, sub, out) in enumerate(chips):
            cx = 20 + width * k + width // 2
            color = PENCIL if out else m.colour(seat)
            need = m.state["need"]
            for j in range(need):
                x = cx + (j - (need - 1) / 2) * 22
                pg.draw.circle(c, color if j < wins else look.mix(STEEL, PAPER, 0.2), (round(x), 98), 8)
                pg.draw.circle(c, BRASS_DARK, (round(x), 98), 8, 2)
            size = 26
            label = look.text(name, size, color, "title")
            while label.get_width() > width - 12 and size > 14:
                size -= 2
                label = look.text(name, size, color, "title")
            rect = label.get_rect(center=(cx, 130))
            c.blit(label, rect)
            if turn == seat:
                pg.draw.line(c, color, (rect.left, rect.bottom + 2), (rect.right, rect.bottom + 2), 3)
            if sub:
                self.blit_text(sub, 18, (cx, 158), PENCIL)

    def draw_footer(self):
        m = self.match
        if m.end and m.end.visible:
            return
        if m.phase == "over":
            won = m.run["cracked"] if m.page else m.banner.startswith("you")
            self.blit_text(m.banner, 40, (300, 600), ACCENT if won else RED, "title")
        else:
            self.draw_status()

    def draw_status(self):
        """The line under the keypad: what just happened, or whose turn it is."""
        m = self.match
        y = 776
        if m.note:
            self.blit_text(m.note, 24, (300, y), RED)
        elif self.now < m.flash_until and m.flash:
            self.blit_text(m.flash, 26, (300, y), m.flash_color, "title")
        elif m.phase == "play" and m.clock_left:
            self.blit_text(f"your guess: {math.ceil(m.clock_left)}", 26, (300, y),
                           RED if m.clock_left <= 3 else m.colour(m.you), "title")
        elif m.phase == "play" and m.page:
            self.blit_text("type the code, then OK", 24, (300, y), m.colour(m.you))
        elif m.phase == "play":
            self.blit_text("your guess: type it, then OK", 24, (300, y), m.colour(m.you))
        elif m.phase == "cpu":
            self.blit_text(f"{m.seat_names[m.turn]} is listening" + "." * (int(self.now * 3) % 4), 24,
                           (300, y), m.colour(m.turn))


async def main():
    pg.mixer.pre_init(22050, -16, 2, 512)
    pg.init()
    pg.display.set_caption("Guess the Number")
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
