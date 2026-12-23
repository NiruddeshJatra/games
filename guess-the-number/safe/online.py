"""Online play: the account screens, matchmaking, leaderboards and a match
against another person on their own device.

Mixed into App (game.py). The server decides everything that matters (whose
turn it is, whether a move is legal, who won, ratings); this side shows it,
asks it about once a second what changed, and sends the player's moves.
"""
import math
import random

import pygame as pg

from engine import net
from engine import roundcard as rc

from . import look
from .look import INK, PENCIL, RED, ACCENT
from engine.textinput import Field, Fields
from . import store
from .ui import Button

GAME = "guess"
GAME_NAMES = [("tictactoe", "Tic Tac Toe"), ("snake", "Snake"), ("dots", "Dots & Boxes"),
              ("guess", "Guess the Number"), ("arczero", "ArcZero")]
ONLINE_SCENES = ("account", "lobby", "join", "waiting", "leaderboard", "profile")
POLL_EVERY = 0.8          # seconds between "what changed?" questions to the server
POLL_TIMEOUT = 4          # a stuck poll or move is dropped; asking twice is harmless (a repeat
                          # move is refused and the board is fetched again)
PATIENCE = 20             # seconds of quick-match searching before offering the computer
START_EARLY = 30          # seconds before a quick match may start with computers in the empty seats
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


class OnlineMixin:

    def init_online(self):
        self.account = net.load_account()
        self.fields = None
        self.request = None            # (Call, on_done) for the button the player just pressed
        self.message = ""
        self.t = 0.0                   # wall clock, runs on every screen
        self.watch = None              # match id being polled (waiting room or a live match)
        self.poll_call, self.poll_at, self.poll_fails = None, 0.0, 0
        self.waiting = None            # the match view while waiting for an opponent
        self.wait_since = 0.0
        self.board_tab, self.board_rows = GAME, None
        self.profile, self.profile_call = None, None
        self.confirm_leave = False
        self.online_mode = "classic" if self.data["options"].get("online_mode") == "classic" else "duel"
        self.online_best = 3           # rounds of a duel in a room; quick matches are always best of 3
        rng = random.Random(61)
        self.field_box = {}
        for size in ((340, 54), (220, 76)):
            self.field_box[size] = look.drawn(look.box(pg.Rect((12, 12), size), INK, 3, rng),
                                               (size[0] + 24, size[1] + 24))

    # ---------------------------------------------------------- server calls

    def send(self, name, on_done, **args):
        """Ask the server for something a button needs. One at a time."""
        if self.request:
            return
        self.message = "one moment..."
        self.request = (net.rpc(name, **args), on_done)

    def token(self):
        return self.account["token"] if self.account else ""

    def signed_out(self, why="please sign in again"):
        self.account = None
        net.save_account(None)
        self.watch, self.match = None, None
        self.go("account")
        self.message = why

    def update_online(self, dt):
        self.t += dt
        net.pump()
        if self.fields:
            action = self.fields.update()
            if action:
                self.field_action(action)
        if self.request and self.request[0].done:
            call, on_done = self.request
            self.request = None
            self.message = ""
            if not call.ok and call.hint == "auth":
                self.signed_out()
                return
            on_done(call)
        if self.profile_call and self.profile_call.done:
            call, self.profile_call = self.profile_call, None
            if call.ok:
                self.profile = call.data
            elif call.hint == "auth":
                self.signed_out()
                return
        self.update_poll()
        m = self.match
        if m and m.mode == "online" and m.move_call and m.move_call.done:
            call, m.move_call = m.move_call, None
            if call.ok:
                self.apply_view(call.data)
            elif call.hint == "auth":
                self.signed_out()
            else:
                m.note = call.error
                self.poll_at = 0.0           # find out what the board really looks like

    def update_poll(self):
        if not self.watch:
            return
        call = self.poll_call
        if call is None:
            if self.t >= self.poll_at:
                self.poll_call = net.rpc("games_poll", p_token=self.token(), p_match=self.watch,
                                         timeout=POLL_TIMEOUT)
            return
        if not call.done:
            return
        self.poll_call, self.poll_at = None, self.t + POLL_EVERY
        if not call.ok:
            if call.hint == "auth":
                self.signed_out()
            else:
                self.poll_fails += 1
            return
        self.poll_fails = 0
        view = call.data
        if view["id"] != self.watch:
            return
        if self.scene == "waiting":
            if view["status"] == "playing":
                self.start_online(view)
            elif view["status"] == "cancelled":
                self.watch = None
                self.go("lobby")
                self.message = "that table was closed"
            else:
                self.waiting = view
                self.refresh_waiting_buttons()
        elif self.match and self.match.mode == "online" and not self.match.move_call:
            self.apply_view(view)

    # ---------------------------------------------------------- screens

    def online_buttons(self, scene):
        back_menu = Button("back", (300, 680), lambda: self.go("menu"), size=(200, 52), seed=9)
        back_lobby = Button("back", (300, 680), lambda: self.go("lobby"), size=(200, 52), seed=9)
        if scene == "account":
            self.fields = Fields([Field("username", (130, 252, 340, 54), "username", 16),
                                  Field("password", (130, 362, 340, 54), "password", 72)])
            return [Button("sign in", (300, 520), self.sign_in, size=(300, 54), seed=71),
                    Button("create account", (300, 595), self.sign_up, size=(300, 54), seed=72),
                    back_menu]
        if scene == "lobby":
            if self.account:
                self.profile_call = net.rpc("games_me", p_token=self.token())
            items = [("quick match", self.quick_match), ("invite friends" if self.players > 2 else "invite a friend",
                                                         self.invite),
                     ("join a friend", lambda: self.go("join")), ("my profile", lambda: self.go("profile")),
                     ("sign out", self.sign_out)]
            if self.players > 2:
                return self.player_buttons(232, "lobby") + [
                    Button(label, (300, 306 + k * 64), action, size=(340, 50), seed=80 + k)
                    for k, (label, action) in enumerate(items)] + [back_menu]
            choice = [Button(self.online_mode_label(), (210, 290), self.next_online_mode, size=(270, 46), seed=86),
                      Button(self.online_best_label(), (450, 290), self.next_online_best, size=(180, 46), seed=87)]
            return self.player_buttons(232, "lobby") + choice + [
                Button(label, (300, 354 + k * 57), action, size=(340, 46), seed=80 + k)
                for k, (label, action) in enumerate(items)] + [back_menu]
        if scene == "join":
            self.fields = Fields([Field("code", (190, 280, 220, 76), "code", 4)])
            return [Button("join", (300, 450), self.join, size=(240, 54), seed=91), back_lobby]
        if scene == "waiting":
            return self.waiting_buttons()
        if scene == "leaderboard":
            self.board_rows = None
            self.load_board(self.board_tab)
            return [Button("Guess the Number", (190, 195), lambda: self.load_board(GAME), size=(200, 48), seed=101),
                    Button("all games", (410, 195), lambda: self.load_board("all"), size=(200, 48), seed=102),
                    back_menu]
        if scene == "profile":
            self.profile = None
            self.profile_call = net.rpc("games_me", p_token=self.token())
            return [back_lobby]
        return []

    def open_online(self):
        self.go("lobby" if self.account else "account")

    # account

    def field_action(self, action):
        if action == "enter":
            if self.scene == "account":
                self.sign_in()
            elif self.scene == "join":
                self.join()
        elif action == "esc":
            self.go("lobby" if self.scene == "join" else "menu")

    def _credentials(self):
        return self.fields["username"].value, self.fields["password"].value

    def sign_in(self):
        name, password = self._credentials()
        if not name or not password:
            self.message = "type your username and password"
            return
        self.send("games_login", self.signed_in, p_username=name, p_password=password)

    def sign_up(self):
        name, password = self._credentials()
        if not 3 <= len(name) <= 16:
            self.message = "usernames are 3-16 letters, numbers or _"
        elif len(password) < 6:
            self.message = "passwords need at least 6 characters"
        else:
            self.send("games_signup", self.signed_in, p_username=name, p_password=password)

    def signed_in(self, call):
        if not call.ok:
            self.message = call.error
            return
        self.account = {"username": call.data["username"], "token": call.data["token"]}
        net.save_account(self.account)
        self.go("lobby")

    def sign_out(self):
        net.rpc("games_logout", p_token=self.token())     # no need to wait for the answer
        self.account = None
        net.save_account(None)
        self.go("menu")

    # finding an opponent

    def online_mode_label(self):
        return "Safecracker Duel" if self.online_mode == "duel" else "classic: 1 to 100"

    def online_best_label(self):
        return f"room: best of {self.online_best}" if self.online_mode == "duel" else "first to 3"

    def relabel_choice(self):
        for b in self.buttons:
            if b.action == self.next_online_mode:
                b.label = self.online_mode_label()
            elif b.action == self.next_online_best:
                b.label = self.online_best_label()

    def next_online_mode(self):
        self.online_mode = "classic" if self.online_mode == "duel" else "duel"
        self.data["options"]["online_mode"] = self.online_mode
        store.save(self.data)
        self.relabel_choice()

    def next_online_best(self):
        if self.online_mode == "duel":
            self.online_best = {1: 3, 3: 5, 5: 1}[self.online_best]
            self.relabel_choice()

    def table_mode(self):
        return self.online_mode if self.players == 2 else "classic"      # a duel is for two

    def quick_match(self):
        self.send("games_quick_match", self.got_table, p_token=self.token(), p_game=GAME, p_seats=self.players,
                  p_mode=self.table_mode())

    def invite(self):
        self.send("games_create_room", self.got_table, p_token=self.token(), p_game=GAME, p_seats=self.players,
                  p_mode=self.table_mode(), p_best=self.online_best)

    def start_now(self):
        if self.watch:
            self.send("games_start_now", self.got_table, p_token=self.token(), p_match=self.watch)

    def people_waiting(self):
        return [p for p in (self.waiting or {}).get("players") or [] if not p["bot"]]

    def can_start_now(self):
        v = self.waiting
        if not v or not v.get("host") or len(self.people_waiting()) < 2:
            return False
        return v["kind"] == "room" or self.t - self.wait_since >= START_EARLY

    def waiting_buttons(self):
        buttons = []
        if self.can_start_now():
            empty = self.waiting["seats"] - len(self.people_waiting())
            buttons.append(Button("start now" + (f" (+{empty} computer)" if empty == 1 else
                                                 f" (+{empty} computers)" if empty else ""),
                                  (300, 590), self.start_now, size=(420, 54), seed=122))
        alone = self.waiting and self.waiting["kind"] == "quick" and len(self.people_waiting()) < 2
        if alone and self.t - self.wait_since > PATIENCE:
            buttons.append(Button("play the computer instead", (300, 590), self.play_computer_instead,
                                  size=(420, 54), seed=121))
        return buttons + [Button("cancel", (300, 680), self.cancel_wait, size=(200, 52), seed=9)]

    def refresh_waiting_buttons(self):
        new = self.waiting_buttons()
        if [b.label for b in new] != [b.label for b in self.buttons]:
            self.buttons, self.focus = new, 0

    def join(self):
        code = self.fields["code"].value
        if len(code) != 4:
            self.message = "the code has 4 letters"
            return
        self.send("games_join_room", self.got_table, p_token=self.token(), p_game=GAME, p_code=code)

    def got_table(self, call):
        if not call.ok:
            self.message = call.error
            return
        view = call.data
        self.watch, self.poll_at = view["id"], self.t + POLL_EVERY
        if view["status"] == "playing":
            self.start_online(view)
        else:
            self.waiting, self.wait_since = view, self.t - view.get("waited_ms", 0) / 1000
            self.go("waiting")

    def cancel_wait(self, then=None):
        if self.watch:
            net.rpc("games_leave", p_token=self.token(), p_match=self.watch)
        self.watch, self.waiting = None, None
        if then:
            then()
        else:
            self.go("lobby")

    def play_computer_instead(self):
        self.cancel_wait(lambda: self.start("duel", "logical") if self.table_mode() == "duel"
                         else self.start("cpu", "medium"))

    # leaderboard

    def load_board(self, tab):
        self.board_tab, self.board_rows = tab, None
        self.send("games_leaderboard", self.got_board, p_game=tab, p_limit=12)

    def got_board(self, call):
        if call.ok:
            self.board_rows = call.data
        else:
            self.message = call.error

    # ---------------------------------------------------------- an online match

    def start_online(self, view):
        self.watch = view["id"]
        self.waiting = None
        self.start("online", players=view["seats"])
        m = self.match
        m.id, m.you, m.version, m.view = view["id"], view["you"], -1, None
        m.score = {"me": 0, "them": 0, "draw": 0}
        m.wins = {}                    # rounds won per name, for the 3-4 player header
        m.move_call, m.note, m.finished, m.deadline = None, "", False, None
        m.leaving_to = None
        st = view["state"]
        if st.get("mode") == "duel":
            self.apply_view(view)
            self.begin_duel(st)
            return
        m.shown = (st["round"], len(st["log"]))
        self.apply_view(view)
        m.state = st

    def apply_view(self, view):
        m = self.match
        if view["id"] != m.id or view["version"] < m.version:
            return
        if view["version"] > m.version:
            ms = view["ms_left"]
            m.deadline = None if ms is None else self.now + ms / 1000
        m.starts_at = self.now + (view.get("starts_ms") or 0) / 1000
        m.version, m.view, m.you = view["version"], view, view["you"]   # seats change on a rematch
        marks = view["state"]["marks"]
        m.mine = marks[str(m.you)]
        m.seat_names, bots = {}, 0
        for p in view["players"]:
            if p["bot"]:
                bots += 1
            m.seat_names[p["seat"]] = ("you" if p["seat"] == m.you else p["username"] if not p["bot"]
                                       else "computer" if view["seats"] == 2 else f"computer {bots}")
        m.me = next(p for p in view["players"] if p["seat"] == m.you)
        others = [p for p in view["players"] if p["seat"] != m.you]
        if view["seats"] == 2:
            them = others[0]
            m.theirs = marks[str(them["seat"])]
            m.opponent = {"username": m.seat_names[them["seat"]], "rating": them["rating"] or 1000}
        else:
            m.theirs, m.opponent = None, {"username": "", "rating": 1000}

    def my_turn(self):
        m = self.match
        v = m.view
        return (v and v["status"] == "playing" and v["turn"] == m.you and not m.move_call
                and not m.me["out"] and m.phase in ("live", "play"))

    def turn_name(self):
        m = self.match
        return m.seat_names.get(m.view["turn"], "?") if m.view and m.view["turn"] else ""

    def update_online_match(self):
        """Runs every frame of an online match: shows each new guess, then follows the server."""
        m = self.match
        v = m.view
        if m.phase == "intro":
            if self.now >= m.wait_until:
                m.phase = "live"
            return
        if m.phase == "cracked" and m.end:                 # the round card, until the next round starts
            if v["status"] == "over":
                self.finish_online()
            elif self.round_card_done():
                m.end, m.phase = None, "live"
                self.turn_needle(100)
                self.sounds.play("clunk")
            return
        if m.phase in ("anim", "cracked"):
            if self.now >= m.wait_until:
                m.phase = "live"
            return
        if m.phase in ("live", "play") and v:
            events = self.new_guesses(v["state"])
            missed, before = v["state"].get("miss") or {}, m.state.get("miss") or {}
            m.state = v["state"]
            for seat, n in missed.items():
                if n > before.get(seat, 0) and v["status"] == "playing":
                    m.flash = f"{m.seat_names[int(seat)]} ran out of time: turn skipped"
                    m.flash_color, m.flash_until = RED, self.now + 2.5
                    self.sounds.play("draw")
            if events:
                e = events[-1]
                self.show_guess(e["s"], e["g"], e["r"])
                if e["r"] == "hit":
                    self.sounds.play("win" if e["s"] == m.you else "lose")
                    self.shake = 0.2
                    m.phase, m.wait_until = "cracked", self.now + 0.8
                    if v["status"] == "playing":
                        self.round_card(e["s"], e["g"], m.state.get("rounds") or [], self.press_next)
                else:
                    self.sounds.play("clunk")
                    m.phase, m.wait_until = "anim", self.now + 0.7
                return
            if v["status"] == "over":
                self.finish_online()
                return
            m.phase = "play" if self.my_turn() else "live"
            if m.phase != "play":
                m.entry = ""
            if v["turn"]:
                m.turn = v["turn"]
        elif m.phase == "over" and v and v.get("next_match"):
            self.watch = v["next_match"]
            m.id, m.version, m.view, m.finished, m.note = v["next_match"], -1, None, False, ""
            m.shown, m.phase, m.entry, m.end = (1, 0), "live", "", None
            self.sounds.music("play")
            self.poll_at = 0.0
            self.turn_needle(100)
            self.sounds.play("clunk")

    def new_guesses(self, state):
        """Guesses in this view that the screen has not shown yet (across a cracked safe too)."""
        m = self.match
        shown_round, shown_len = m.shown
        if state["round"] == shown_round:
            events = state["log"][shown_len:]
        else:
            rev = state.get("reveal")
            events = (rev["log"][shown_len:] if rev and rev["round"] == shown_round else []) + state["log"]
        m.shown = (state["round"], len(state["log"]))
        return events

    def guess_online(self, guess):
        m = self.match
        if not self.my_turn():
            return
        self.turn_needle(guess)
        m.note, m.entry = "", ""
        m.move_call = net.rpc("games_move", p_token=self.token(), p_match=m.id, p_move={"guess": guess},
                              timeout=POLL_TIMEOUT)
        m.phase = "live"

    def finish_online(self):
        m = self.match
        m.finished = True
        self.online_over()

    def online_over(self):
        m, v = self.match, self.match.view
        winner = v["winner"]
        who = "draw" if winner == 0 else "me" if winner == m.you else "them"
        them = m.opponent["username"] if m.players == 2 else m.seat_names.get(winner, "")
        m.score[who] += 1
        if winner:
            m.wins[m.seat_names[winner]] = m.wins.get(m.seat_names[winner], 0) + 1
        m.phase = "over"
        reason = v["end_reason"]
        if who == "draw":
            m.banner = "it's a draw"
            self.sounds.play("draw")
        elif who == "me":
            m.banner = "you win!"
            self.sounds.play("win")
            self.shake = 0.25
        else:
            m.banner = f"{them} wins"
            self.sounds.play("lose")
        mine_out = m.me["out"]
        if m.players > 2:
            m.reason = ("you ran out of time" if mine_out == "timeout" else "you left the game" if mine_out
                        else "everyone else is out" if who == "me" and reason in ("timeout", "resign")
                        else "everyone left" if reason == "abandoned" else "")
        elif reason == "timeout":
            m.reason = f"{them} ran out of time" if who == "me" else "you ran out of time"
        elif reason == "resign":
            m.reason = f"{them} left the game" if who == "me" else "you left the game"
        else:
            m.reason = ""
        delta = m.me["delta"] or 0
        m.hint = f"rating {delta:+d}  ->  {v['rating']}"
        rev = m.state.get("reveal")
        story = self.duel_match_lines() if m.duel else [f"the last safe opened on {rev['secret']}"] if rev else []
        card = self.match_card({"me": "win", "them": "lose", "draw": "draw"}[who], winner, m.state.get("rounds") or [],
                               self.match_items(), xp=m.me.get("xp_gain"),
                               lines=rc.match_lines(m.reason, m.hint, []) + story)
        self.over_buttons = card.buttons

    def rematch(self):
        m = self.match
        if m.me["rematch"]:
            return
        self.send("games_rematch", self.got_rematch, p_token=self.token(), p_match=m.id)

    def got_rematch(self, call):
        if call.ok:
            self.apply_view(call.data)
        else:
            self.match.note = call.error

    def new_opponent(self):
        self.watch = None
        self.players = self.match.players
        self.quick_match()

    def leave_match(self):
        if not self.confirm_leave:
            self.confirm_leave = True
            self.pause_buttons[1].label = "tap again: counts as a loss"
            return
        m = self.match
        if m.view and m.view["status"] == "playing" and not m.me["out"]:
            net.rpc("games_leave", p_token=self.token(), p_match=m.id)
        self.quit_match()

    # ---------------------------------------------------------- drawing

    def draw_fields(self):
        if not self.fields:
            return
        for k, f in enumerate(self.fields.fields):
            box = self.field_box[f.rect.size]
            box.set_alpha(255 if k == self.fields.focus else 140)
            self.canvas.blit(box, f.rect.move(-12, -12))
            shown = "*" * len(f.value) if f.kind == "password" else f.value
            size = 56 if f.kind == "code" else 32
            surf = look.text(shown, size, ACCENT if f.kind == "code" else INK,
                              "title" if f.kind == "code" else "hand")
            if f.kind == "code":
                rect = surf.get_rect(center=f.rect.center)
            else:
                rect = surf.get_rect(midleft=(f.rect.left + 16, f.rect.centery))
            self.canvas.blit(surf, rect)
            if k == self.fields.focus and int(self.t * 2) % 2 == 0:
                x = rect.right + 3 if f.value else (f.rect.centerx if f.kind == "code" else f.rect.left + 16)
                pg.draw.line(self.canvas, INK, (x, f.rect.top + 12), (x, f.rect.bottom - 12), 2)

    def draw_online_page(self):
        scene, text = self.scene, self.blit_text
        if scene == "account":
            text("sign in", 64, (300, 110), kind="title")
            text("one account for every niruddeshjatra game", 24, (300, 168), PENCIL)
            text("username", 24, (300, 234), PENCIL)
            text("password", 24, (300, 344), PENCIL)
            self.draw_fields()
            text("new here? pick a name and a password, then create account", 20, (300, 446), PENCIL)
        elif scene == "lobby":
            text("play online", 64, (300, 110), kind="title")
            name = self.account["username"] if self.account else ""
            stats = ((self.profile or {}).get("games") or {}).get(GAME)
            line = f"signed in as {name}"
            if stats and stats["played"]:
                line += f"  ·  rating {stats['rating']}  ·  #{stats['rank']}"
            text(line, 24, (300, 172), ACCENT)
        elif scene == "join":
            text("join a friend", 64, (300, 120), kind="title")
            text("type the 4-letter code your friend sees", 24, (300, 190), PENCIL)
            self.draw_fields()
        elif scene == "waiting":
            self.draw_waiting()
        elif scene == "leaderboard":
            text("leaderboard", 64, (300, 100), kind="title")
            self.draw_board_rows()
        elif scene == "profile":
            self.draw_profile()
        if self.message:
            bad = self.message != "one moment..."
            text(self.message, 24, (300, 470 if scene == "account" else 620), RED if bad else PENCIL)

    def draw_waiting(self):
        text, v = self.blit_text, self.waiting or {}
        dots = "." * (int(self.t * 3) % 4)
        seats, people = v.get("seats", 2), self.people_waiting()
        waited = self.t - self.wait_since
        if v.get("kind") == "room":
            text("share this code", 56, (300, 130), kind="title")
            text(v.get("code") or "", 130, (300, 265), ACCENT, "title")
            text("friends open Play Online, then Join a friend", 22, (300, 360), PENCIL)
        else:
            text("finding players" if seats > 2 else "finding an opponent", 56, (300, 130), kind="title")
            text(f"{int(waited)} s" + dots, 30, (300, 230), PENCIL)
        if v.get("mode") == "duel":
            text(f"Safecracker Duel, best of {v.get('best') or 3}", 26, (300, 182), PENCIL)
        if seats > 2 or v.get("kind") == "room":
            text(f"{len(people)} of {seats} players here" + ("" if len(people) == seats else dots), 28, (300, 420))
            names = ", ".join("you" if p["seat"] == v.get("you") else p["username"] for p in people)
            for k, line in enumerate(look.wrap(names, 22, 500)):
                text(line, 22, (300, 458 + k * 28), PENCIL)
            if (v.get("host") and v.get("kind") == "quick" and len(people) >= 2 and waited < START_EARLY):
                text(f"in {int(START_EARLY - waited) + 1} s you can start with computers in the empty seats",
                     20, (300, 540), PENCIL)
            elif not v.get("host") and len(people) < seats:
                text("the first player can start early", 20, (300, 540), PENCIL)
        elif waited > PATIENCE:
            text("nobody else is around right now", 26, (300, 420))

    def draw_board_rows(self):
        rows, text = self.board_rows, self.blit_text
        if rows is None:
            return
        if not rows:
            text("no games played yet. be the first!", 26, (300, 300), PENCIL)
            return
        everyone = self.board_tab == "all"
        heads = ("#", "player", "wins" if everyone else "rating", "played" if everyone else "W-D-L")
        cols = (70, 110, 380, 500)
        for x, h in zip(cols, heads):
            surf = look.text(h, 22, PENCIL)
            self.canvas.blit(surf, surf.get_rect(midleft=(x, 250)) if x < 300 else surf.get_rect(center=(x, 250)))
        me = self.account["username"].lower() if self.account else None
        for k, row in enumerate(rows[:12]):
            y = 288 + k * 32
            color = ACCENT if row["username"].lower() == me else INK
            values = (str(row["rank"]), row["username"],
                      str(row["wins"] if everyone else row["rating"]),
                      str(row["played"]) if everyone else f"{row['wins']}-{row['draws']}-{row['losses']}")
            for x, value in zip(cols, values):
                surf = look.text(value, 24, color)
                self.canvas.blit(surf, surf.get_rect(midleft=(x, y)) if x < 300 else surf.get_rect(center=(x, y)))

    def draw_profile(self):
        p, text = self.profile, self.blit_text
        if not p:
            text("your profile", 64, (300, 110), kind="title")
            return
        text(p["username"], 72, (300, 110), ACCENT, "title")
        joined = p.get("joined") or ""
        if len(joined) >= 7:
            text(f"playing since {MONTHS[int(joined[5:7]) - 1]} {joined[:4]}", 24, (300, 172), PENCIL)
        games = p.get("games") or {}
        for k, (key, title) in enumerate(GAME_NAMES):
            y = 250 + k * 78
            surf = look.text(title, 32, INK, "title")
            self.canvas.blit(surf, surf.get_rect(midleft=(70, y)))
            s = games.get(key)
            if s and s["played"]:
                line = f"rating {s['rating']}  ·  #{s['rank']}"
                sub = f"{s['wins']} won · {s['draws']} drawn · {s['losses']} lost · best streak {s['best_streak']}"
            else:
                line, sub = "not played yet", ""
            surf = look.text(line, 26, ACCENT if sub else PENCIL)
            self.canvas.blit(surf, surf.get_rect(midright=(530, y)))
            if sub:
                surf = look.text(sub, 20, PENCIL)
                self.canvas.blit(surf, surf.get_rect(midleft=(70, y + 30)))

    def draw_online_chips(self):
        """One name per player along the top, the clock top right."""
        m, v = self.match, self.match.view
        live = m.phase in ("play", "live")
        if v:
            chips = []
            for p in v["players"]:
                sub = "out" if p["out"] else "computer" if p["bot"] else str(p["rating"])
                chips.append((p["seat"], m.seat_names[p["seat"]], m.state["wins"].get(str(p["seat"]), 0),
                              sub, bool(p["out"])))
            self.draw_chips(chips, v["turn"] if live and v["status"] == "playing" else None)
        self.canvas.blit(self.pause_icon, (276, 26))
        self.blit_text(f"round {m.state['round']}", 22, (70, 50), PENCIL)
        if live and m.deadline is not None and v and v["turn"] and v["status"] == "playing":
            left = max(0, math.ceil(m.deadline - self.now))
            left = 20 if left in (21, 22) else left              # the server allows 2 s more than it says
            hurry = left <= 10 and v["turn"] == m.you
            self.blit_text(f"{left // 60}:{left % 60:02d}", 28, (530, 50), RED if hurry else PENCIL)
        if self.poll_fails >= 3:
            self.blit_text("reconnecting...", 20, (90, 80), RED)

    def draw_online_header(self):
        self.draw_online_chips()

    def draw_online_footer(self):
        m = self.match
        y = 776
        if m.phase == "over" and m.end:
            m.end.wait = rc.rematch_words(m.view, m.seat_names, m.note)
        if m.end and m.end.visible:
            return
        if m.phase == "over":
            color = ACCENT if m.banner == "you win!" else PENCIL if m.banner == "it's a draw" else RED
            self.blit_text(m.banner, 40, (300, 580), color, "title")
        elif m.duel:
            return                                 # it has a line of its own
        elif m.note:
            self.blit_text(m.note, 24, (300, y), RED)
        elif self.now < m.flash_until and m.flash:
            self.blit_text(m.flash, 26, (300, y), m.flash_color, "title")
        elif m.move_call:
            self.blit_text("sending...", 26, (300, y), PENCIL)
        elif m.phase == "play":
            self.blit_text("your guess: type it, then OK", 24, (300, y), m.colour(m.you))
        elif m.view and m.view["status"] == "playing" and m.me["out"]:
            self.blit_text("you're out: watching the rest play", 24, (300, y), PENCIL)
        elif m.view and m.view["status"] == "playing":
            self.blit_text(f"{self.turn_name()} is listening" + "." * (int(self.t * 3) % 4), 24,
                           (300, y), PENCIL)
