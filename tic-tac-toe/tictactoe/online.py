"""Online play: the account screens, matchmaking, leaderboards and a match
against another person on their own device.

Mixed into App (game.py). The server decides everything that matters (whose
turn it is, whether a move is legal, who won, ratings); this side shows it,
asks it about once a second what changed, and sends the player's moves.
"""
import math
import random

import pygame as pg

from engine import net, progress

from . import chalk, modes, school, store
from .chalk import CHALK, DIM, PINK, W, YELLOW
from engine.textinput import Field, Fields
from .ui import COLOR, Button, cell_center, mark_strokes, tally_stroke

GAME = "tictactoe"
GAME_NAMES = [("tictactoe", "Tic Tac Toe"), ("snake", "Snake"), ("dots", "Dots & Boxes"),
              ("guess", "Guess the Number"), ("arczero", "ArcZero")]
ONLINE_SCENES = ("account", "lobby", "join", "waiting", "leaderboard", "profile")
POLL_EVERY = 0.8          # seconds between "what changed?" questions to the server
POLL_TIMEOUT = 4          # a stuck poll or move is dropped; asking twice is harmless (a repeat
                          # move is refused and the board is fetched again)
PATIENCE = 20             # seconds of quick-match searching before offering the computer
START_EARLY = 30          # seconds before a quick match may start with computers in the empty seats
CARD_CLOSES = 5           # a how-to card left open on your move closes with this many seconds left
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
        self.lobby_info, self.lobby_call = None, None   # games_lobby: rank, goals, crown, challenges
        self.confirm_leave = False
        rng = random.Random(61)
        self.field_box = {}
        for size in ((340, 54), (220, 76)):
            self.field_box[size] = chalk.drawn(chalk.box(pg.Rect((12, 12), size), CHALK, 3, rng),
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
        self.account, self.lobby_info = None, None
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
                self.got_profile(call.data)
            elif call.hint == "auth":
                self.signed_out()
                return
        if self.lobby_call and self.lobby_call.done:
            call, self.lobby_call = self.lobby_call, None
            if not call.ok and call.hint == "auth":
                self.signed_out()
                return
            self.got_lobby(call)
        self.update_poll()
        m = self.match
        if m and m.mode == "online" and m.react_call and m.react_call.done:
            call, m.react_call = m.react_call, None
            if call.ok:
                self.apply_view(call.data)
            elif call.hint == "auth":
                self.signed_out()
                return
            else:
                self.say(call.error, 2)
        if m and m.mode == "online" and m.move_call and m.move_call.done:
            call, m.move_call = m.move_call, None
            if call.ok:
                self.apply_view(call.data)
            elif call.hint == "auth":
                self.signed_out()
            else:
                self.say(call.error)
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
                self.lobby_call = net.rpc("games_lobby", p_token=self.token(), p_game=GAME)
            return self.lobby_buttons()
        if scene == "join":
            self.fields = Fields([Field("code", (190, 280, 220, 76), "code", 4)])
            return [Button("join", (300, 450), self.join, size=(240, 54), seed=91), back_lobby]
        if scene == "waiting":
            return self.waiting_buttons()
        if scene == "leaderboard":
            self.board_rows = None
            self.load_board(self.board_tab)
            return [Button("Tic Tac Toe", (190, 195), lambda: self.load_board(GAME), size=(200, 48), seed=101),
                    Button("all games", (410, 195), lambda: self.load_board("all"), size=(200, 48), seed=102),
                    back_menu]
        if scene == "profile":
            self.profile = None
            self.profile_call = net.rpc("games_me", p_token=self.token())
            return self.profile_buttons()
        return []

    def lobby_buttons(self):
        items = [(self.mode_label(), self.next_mode), ("quick match", self.quick_match),
                 ("invite friends" if self.players > 2 else "invite a friend", self.invite),
                 ("join a friend", lambda: self.go("join")), ("my profile", lambda: self.go("profile")),
                 ("sign out", self.sign_out)]
        buttons = self.player_buttons(232, "lobby") + [
            Button(label, (300, 292 + k * 52), action, size=(340, 44), seed=80 + k)
            for k, (label, action) in enumerate(items)]
        ch = self.challenge()
        if ch:
            buttons += [Button(f"play {ch['from']}", (180, 652), lambda: self.answer_challenge(True),
                               size=(260, 46), seed=96),
                        Button("not now", (440, 652), lambda: self.answer_challenge(False), size=(180, 46), seed=97)]
        return buttons + [Button("back", (300, 750), lambda: self.go("menu"), size=(200, 52), seed=9)]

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
        self.account, self.lobby_info = None, None
        net.save_account(None)
        self.go("menu")

    # progress: rank, goals, the crown and revenge challenges

    def got_lobby(self, call):
        if not call.ok:
            return                        # the lobby works without it
        self.lobby_info = call.data
        self.refresh_lobby_buttons()

    def refresh_lobby_buttons(self):
        if self.scene == "lobby":
            self.buttons = self.lobby_buttons()
            self.focus = min(self.focus, len(self.buttons) - 1)

    def challenge(self):
        return ((self.lobby_info or {}).get("challenges") or [None])[0]

    def answer_challenge(self, yes):
        ch = self.challenge()
        if ch:
            self.send("games_answer_challenge", lambda call: self.answered_challenge(call, ch, yes),
                      p_token=self.token(), p_challenge=ch["id"], p_yes=yes)

    def answered_challenge(self, call, ch, yes):
        if call.ok or call.error == "that challenge is gone":     # otherwise keep it to try again
            info = self.lobby_info or {}
            info["challenges"] = [c for c in info.get("challenges") or [] if c["id"] != ch["id"]]
            self.refresh_lobby_buttons()
        if not call.ok:
            self.message = call.error
        elif yes:
            self.got_table(call)

    def goal_lines(self):
        lines = []
        for g in (self.lobby_info or {}).get("goals") or []:
            words = progress.goal_text(g["key"], g["target"])
            if g["period"] == "week":
                words = "this week: " + words
            lines.append(f"{words}  {g['progress']}/{g['target']}")
        return lines

    def crown_line(self):
        crown = (self.lobby_info or {}).get("crown")
        if not crown:
            return "crown: up for grabs"
        days, wins = crown["days"], crown["defences"]
        held = "today" if days < 1 else f"{days} day{'s' if days != 1 else ''}"
        return f"crown: {crown['holder']}  ·  {held}  ·  {wins} defence{'s' if wins != 1 else ''}"

    def got_profile(self, data):
        self.profile = data
        if self.scene == "profile":
            self.buttons = self.profile_buttons()
            self.focus = min(self.focus, len(self.buttons) - 1)

    def look_states(self):
        """[(look, open, note)] for the player's XP."""
        xp = (self.profile or {}).get("xp") or 0
        opens = set(progress.looks_open(xp))
        return [(look, look in opens, "" if look in opens else f"opens at {rank}") for look, rank in progress.LOOKS]

    def profile_buttons(self):
        back = Button("back", (300, 740), lambda: self.go("lobby"), size=(200, 52), seed=9)
        if not self.profile or "xp" not in self.profile:
            return [back]
        mine = self.profile.get("look") or "classic"
        return [Button(look, (70 + k * 115, 618), lambda look=look: self.set_look(look), size=(104, 44),
                       seed=120 + k, on=look == mine) for k, (look, _, _) in enumerate(self.look_states())] + [back]

    def set_look(self, look):
        state = next(st for st in self.look_states() if st[0] == look)
        if not state[1]:
            self.message = f"{look} {state[2]}"
            return
        self.send("games_set_look", self.got_look, p_token=self.token(), p_look=look)

    def got_look(self, call):
        if not call.ok:
            self.message = call.error
            return
        self.profile["look"] = call.data["look"]
        self.got_profile(self.profile)

    def revenge(self):
        self.send("games_revenge", self.got_table, p_token=self.token(), p_match=self.match.id)

    # finding an opponent

    def online_mode(self):
        """The mode picked in the lobby (mixed until one is picked; no ultimate for 3-4)."""
        mode = self.data["options"].get("online_mode", "mixed")
        return mode if mode in modes.available(self.players) else "mixed"

    def mode_label(self):
        return f"mode: {modes.NAMES[self.online_mode()]}"

    def next_mode(self):
        choices = modes.available(self.players)
        mode = choices[(choices.index(self.online_mode()) + 1) % len(choices)]
        self.data["options"]["online_mode"] = mode
        store.save(self.data)
        for button in self.buttons:
            if button.action == self.next_mode:
                button.label = self.mode_label()

    def quick_match(self):
        self.send("games_quick_match", self.got_table, p_token=self.token(), p_game=GAME, p_seats=self.players,
                  p_mode=self.online_mode())

    def invite(self):
        self.send("games_create_room", self.got_table, p_token=self.token(), p_game=GAME, p_seats=self.players,
                  p_mode=self.online_mode())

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
        self.cancel_wait(lambda: self.start("cpu", "medium"))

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
        m.react_call, m.react_after, m.view_at = None, 0.0, self.now
        m.miss, m.inround, m.outlines_drawn, m.srv_round, m.them_seat = {}, set(), 0, 1, None
        self.apply_view(view)
        self.layer.fill((0, 0, 0, 0))         # start() drew a default board; draw this round's
        self.ink.queue.clear()
        self.begin_round()

    def online_round_rules(self, st):
        """Set the board up for the round the server is playing."""
        m = self.match
        m.rmode = st.get("rmode") or "classic"
        m.n = st["n"]
        m.scale = 3 / m.n
        m.rules = None if m.rmode == "ultimate" else school._rules(
            m.n, st.get("k") or 3, misere=bool(st.get("misere")), gravity=bool(st.get("gravity")),
            vanish=st.get("vanish") or 0, cap=st.get("cap") or 0)
        m.srv_round = st.get("round") or 1
        m.inround = set(st.get("inround") or ())
        m.outlines_drawn = 0

    def online_card_mode(self, first=False):
        """The how-to card for this round. A mixed match opens with the mixed card."""
        m = self.match
        st = m.view["state"] if m.view else {}
        if first and st.get("mode") == "mixed" and m.srv_round == 1 and not self.data["options"].get("seen_mixed"):
            return "mixed"
        return m.rmode or "classic"

    def say(self, note, secs=None):
        """A line under the board: for secs seconds, or until the next move."""
        m = self.match
        m.note, m.note_until = note, self.now + secs if secs else math.inf

    def apply_view(self, view):
        m = self.match
        if view["id"] != m.id or view["version"] < m.version:
            return
        if view["version"] > m.version:
            ms = view["ms_left"]
            m.deadline = None if ms is None else self.now + ms / 1000
        m.version, m.view, m.you = view["version"], view, view["you"]   # seats change on a rematch
        marks = view["state"]["marks"]
        m.mine = marks[str(m.you)]
        m.view_at = self.now
        m.colors, used = dict(COLOR), set()       # a look colours its player's mark, first come first served
        for p in sorted(view["players"], key=lambda p: p["seat"]):
            look = p.get("look")
            if not p["bot"] and look in progress.LOOK_COLORS and look not in used:
                m.colors[marks[str(p["seat"])]] = progress.LOOK_COLORS[look]
                used.add(look)
        m.seat_names, bots = {}, 0
        for p in view["players"]:
            if p["bot"]:
                bots += 1
            m.seat_names[p["seat"]] = ("you" if p["seat"] == m.you else p["username"] if not p["bot"]
                                       else "computer" if view["seats"] == 2 else f"computer {bots}")
        m.me = next(p for p in view["players"] if p["seat"] == m.you)
        others = [p for p in view["players"] if p["seat"] != m.you]
        miss = view["state"].get("miss") or {}
        for seat, k in miss.items():
            if k > m.miss.get(seat, 0) and view["status"] == "playing":
                self.say(f"time's up: turn skipped ({k} of {modes.MISSES})" if int(seat) == m.you
                         else f"time's up: {m.seat_names.get(int(seat), '?')} skipped", 3)
        m.miss = dict(miss)
        if view["seats"] == 2:
            them = others[0]
            m.them_seat = them["seat"]
            m.theirs = marks[str(them["seat"])]
            m.opponent = {"username": m.seat_names[them["seat"]], "rating": them["rating"] or 1000}
        else:
            m.theirs, m.opponent = None, {"username": "", "rating": 1000}

    # rank, head-to-head and stickers

    def header_sub(self, seat):
        """The line under a name in a 2-player match: rating and rank."""
        m, v = self.match, self.match.view
        p = next((p for p in v["players"] if p["seat"] == seat), None) if v else None
        rating = v["rating"] if v and seat == m.you else (p or {}).get("rating") or 1000
        rank = (p or {}).get("rank")
        return f"{rating} · {rank}" if rank else str(rating)

    def h2h_line(self):
        m = self.match
        h = (m.view or {}).get("h2h")
        if not h:
            return None
        you, them = h["you"], h["them"]
        if you == them == 0 and not h.get("draws"):
            return "first meeting"
        if you > them:
            return f"you lead {you}-{them}"
        if them > you:
            return f"{m.opponent['username']} leads {them}-{you}"
        return f"level {you}-{them}"

    def sticker_spots(self):
        """The sticker row under the board: (key, rect) for each."""
        spots = []
        for k, (key, _) in enumerate(progress.STICKERS):
            rect = pg.Rect(0, 0, 78, 34)
            rect.center = (75 + k * 90, 764)
            spots.append((key, rect))
        return spots

    def sticker_key(self, pos):
        return next((key for key, rect in self.sticker_spots() if rect.collidepoint(pos)), None)

    def send_sticker(self, key):
        m = self.match
        if m.react_call or self.now < m.react_after:
            return
        m.react_call = net.rpc("games_react", p_token=self.token(), p_match=m.id, p_sticker=key,
                               timeout=POLL_TIMEOUT)
        m.react_after = self.now + 3

    def sticker_rows(self):
        """Stickers sent in the last 2 s: [(seat, key)]."""
        m, v = self.match, self.match.view
        if not v:
            return []
        age = (self.now - m.view_at) * 1000
        return [(p["seat"], p["sticker"]) for p in v["players"]
                if p.get("sticker") and p.get("sticker_ms") is not None and p["sticker_ms"] + age < 2000]

    def draw_sticker_row(self):
        cooling = self.match.react_call or self.now < self.match.react_after
        names = dict(progress.STICKERS)
        for key, rect in self.sticker_spots():
            self.blit_text(names[key], 24, rect.center, DIM if cooling else CHALK)

    def draw_floating_stickers(self):
        m, v = self.match, self.match.view
        names = dict(progress.STICKERS)
        seats = [p["seat"] for p in v["players"]] if v else []
        age = (self.now - m.view_at) * 1000
        for seat, key in self.sticker_rows():
            ms = next(p["sticker_ms"] for p in v["players"] if p["seat"] == seat) + age
            rise = 14 * min(ms, 2000) / 2000
            if m.players == 2:
                x, y = (100 if seat == m.you else 500), 118 - rise
            else:
                width = W // len(seats)
                x, y = width * seats.index(seat) + width // 2 + 52, 100 - rise   # beside the mark
            self.blit_text(names.get(key, key), 32, (x, y), YELLOW, "title")

    def my_turn(self):
        m = self.match
        v = m.view
        return (v and v["status"] == "playing" and v["turn"] == m.you and not m.move_call
                and not m.me["out"] and m.phase in ("live", "play"))

    def turn_name(self):
        m = self.match
        return m.seat_names.get(m.view["turn"], "?") if m.view and m.view["turn"] else ""

    def update_online_match(self):
        """Runs every frame of an online match, after the chalk has been drawn."""
        m = self.match
        v = m.view
        if m.phase in ("live", "play") and v and not self.ink.busy():
            st = v["state"]
            if (st.get("round") or 1) != m.srv_round and st.get("prev"):
                self.end_online_round(st["prev"])
                return
            self.sync_board(st["board"], st.get("won"))
            self.sync_outlines(st)
            m.forced = st.get("forced")
            m.order = {st["marks"][seat]: list(cells) for seat, cells in (st.get("order") or {}).items()}
            if v["status"] == "over" and not self.ink.busy():
                self.finish_online()
                return
        if m.phase in ("live", "play"):
            m.phase = "play" if self.my_turn() else "live"
            if self.card and m.phase == "play" and m.deadline is not None and self.clock_left() <= CARD_CLOSES:
                self.close_card()          # the card must not cost the turn
            if v and v["turn"]:
                m.turn = v["state"]["marks"][str(v["turn"])]
        elif m.phase == "roundover" and not self.ink.busy() and self.now >= m.next_at:
            m.phase, m.erase_at = "erase", self.now
            self.sounds.play("erase")
        elif m.phase == "ending" and not self.ink.busy():
            self.online_over()
        elif m.phase == "over" and v and v.get("next_match"):
            self.watch = v["next_match"]
            m.id, m.version, m.view, m.finished, m.note = v["next_match"], -1, None, False, ""
            m.round += 1
            self.poll_at = 0.0
            m.phase, m.erase_at = "erase", self.now
            self.sounds.play("erase")

    def end_online_round(self, prev):
        """The server has moved on to the next round: finish drawing the last one, strike its line
        and say who took it. The board is wiped and the next round drawn after a moment."""
        m, st = self.match, self.match.view["state"]
        self.sync_board(prev["board"], prev.get("won"))
        line, winner = prev.get("line"), prev.get("winner") or 0
        if line:
            ult = prev.get("mode") == "ultimate"
            maker = (prev.get("won") if ult else prev["board"])[line[0]]    # in misere, the loser
            self.strike(line, maker, 3 if ult else prev["n"])
        if not winner:
            m.banner = f"round {prev['round']} is a draw"
            self.sounds.play("draw")
        elif winner == m.you:
            m.banner = f"you take round {prev['round']}!"
            self.sounds.play("win")
            self.shake = 0.2
        else:
            m.banner = f"{m.seat_names.get(winner, '?')} takes round {prev['round']}"
            self.sounds.play("lose")
        m.note, m.phase, m.next_at = "", "roundover", self.now + 2.2

    def sync_outlines(self, st):
        """Misere with 3-4: a player who made a line is out of the round; their line is struck in grey."""
        m = self.match
        outlines = st.get("outlines") or []
        for line in outlines[m.outlines_drawn:]:
            self.strike(line, None, m.n, DIM)
        m.outlines_drawn = len(outlines)
        inround = set(st.get("inround") or ())
        knocked = {p["seat"] for p in m.view["players"] if p["out"]}
        for seat in m.inround - inround - knocked:
            self.say("you made a line: out this round" if seat == m.you
                     else f"{m.seat_names.get(seat, '?')} made a line: out this round", 3)
        m.inround = inround

    def sync_board(self, board, won=None):
        m = self.match
        if len(board) != len(m.board):
            self.redraw_board(board, won)
            return
        for i, ch in enumerate(board):
            have = m.board[i]
            if ch == "." and have:
                if m.rules and m.rules.get("vanish"):     # vanishing: the oldest mark was rubbed off
                    m.board[i] = ""
                    self.wipe_cell(i)
                    continue
                self.redraw_board(board, won)  # a move of ours was refused: draw the board as it is
                return
            if ch != "." and not have:
                m.board[i] = ch
                self.draw_mark(i, ch)
        for b, ch in enumerate(won or ""):          # ultimate: a big mark over each small board won
            state = "" if ch == "." else "draw" if ch == "=" else ch
            if state != m.won[b]:
                m.won[b] = state
                if state != "draw":
                    for k, stroke in enumerate(mark_strokes(state, cell_center(b, 3), self.rng, 0.95, m.colors[state])):
                        self.ink.add(stroke, self.now + 0.3 + k * 0.15, 0.26 if state == "O" else 0.13)

    def draw_mark(self, i, mark):
        m = self.match
        for k, stroke in enumerate(mark_strokes(mark, cell_center(i, m.n), self.rng, m.scale, m.colors[mark])):
            self.ink.add(stroke, self.now + k * 0.15, 0.26 if mark == "O" else 0.13)
        self.sounds.play("chalk")

    def redraw_board(self, board, won=None):
        m = self.match
        self.ink.queue.clear()
        self.layer.fill((0, 0, 0, 0))
        rng = random.Random(4)
        for a, b, width, color in self.grid_strokes():
            chalk.line(a, b, width, color, rng).paint(self.layer, 1.0)
        m.board = ["" if ch == "." else ch for ch in board]
        for i, ch in enumerate(board):
            if ch != ".":
                for stroke in mark_strokes(ch, cell_center(i, m.n), rng, m.scale, m.colors[ch]):
                    stroke.paint(self.layer, 1.0)
        m.won = ["" if ch == "." else "draw" if ch == "=" else ch for ch in (won or "." * 9)]
        for b, state in enumerate(m.won):
            if state not in ("", "draw"):
                for stroke in mark_strokes(state, cell_center(b, 3), rng, 0.95, m.colors[state]):
                    stroke.paint(self.layer, 1.0)

    def place_online(self, i):
        m = self.match
        if not self.my_turn() or m.board[i]:
            return
        m.board[i] = m.mine
        self.draw_mark(i, m.mine)
        m.note = ""
        m.move_call = net.rpc("games_move", p_token=self.token(), p_match=m.id, p_move={"cell": i},
                              timeout=POLL_TIMEOUT)
        m.phase = "live"

    def finish_online(self):
        m = self.match
        m.finished = True
        st = m.view["state"]
        line = st.get("line")
        if line:
            maker = (st.get("won") if m.is_ultimate else st["board"])[line[0]]
            self.strike(line, maker, 3 if m.is_ultimate else None)
            m.phase = "ending"
        else:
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
        wins = v["state"].get("wins") or {}
        if m.players == 2 and wins and m.them_seat:
            rounds = f"rounds {wins.get(str(m.you), 0)}-{wins.get(str(m.them_seat), 0)}"
            m.reason = f"{m.reason}  ·  {rounds}" if m.reason else rounds
        delta = m.me["delta"] or 0
        m.hint = f"rating {delta:+d}  ->  {v['rating']}"
        if m.me.get("xp_gain"):
            m.hint += f"  ·  +{m.me['xp_gain']} xp"
        m.cheers = []
        if m.me.get("rank_up"):
            m.cheers.append(f"you reached {m.me['rank_up']}!")
        if v.get("crown") and winner:
            name = "you" if winner == m.you else m.seat_names.get(winner, "?")
            m.cheers.append(f"{name} {'took' if v['crown'] == 'taken' else 'kept'} the crown")
        for g in m.me.get("goals_done") or []:
            m.cheers.append(f"goal done: {progress.goal_text(g['key'], g['target'])} "
                            f"+{50 if g['period'] == 'day' else 200}")
        if who != "draw" and m.score[who] <= 15 and m.players == 2:
            mark = m.mine if who == "me" else m.theirs
            self.ink.add(tally_stroke("L" if who == "me" else "R", m.score[who] - 1, m.colors[mark], self.rng),
                         self.now + 0.2, 0.09)
        them = next((p for p in v["players"] if p["seat"] == m.them_seat), None) if m.players == 2 else None
        if them and not them["bot"] and winner == m.them_seat:      # lost to a person: offer revenge
            items = [("rematch", self.rematch), ("revenge", self.revenge), ("new game", self.new_opponent),
                     ("menu", self.quit_match)]
            self.over_buttons = [Button(label, (78 + k * 148, 694), action, size=(138, 48), seed=111 + k)
                                 for k, (label, action) in enumerate(items)]
        else:
            self.over_buttons = [Button("rematch", (128, 694), self.rematch, size=(156, 48), seed=111),
                                 Button("new game", (300, 694), self.new_opponent, size=(156, 48), seed=112),
                                 Button("menu", (472, 694), self.quit_match, size=(156, 48), seed=113)]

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
            surf = chalk.text(shown, size, YELLOW if f.kind == "code" else CHALK,
                              "title" if f.kind == "code" else "hand")
            if f.kind == "code":
                rect = surf.get_rect(center=f.rect.center)
            else:
                rect = surf.get_rect(midleft=(f.rect.left + 16, f.rect.centery))
            self.canvas.blit(surf, rect)
            if k == self.fields.focus and int(self.t * 2) % 2 == 0:
                x = rect.right + 3 if f.value else (f.rect.centerx if f.kind == "code" else f.rect.left + 16)
                pg.draw.line(self.canvas, CHALK, (x, f.rect.top + 12), (x, f.rect.bottom - 12), 2)

    def draw_online_page(self):
        scene, text = self.scene, self.blit_text
        if scene == "account":
            text("sign in", 64, (300, 110), kind="title")
            text("one account for every niruddeshjatra game", 24, (300, 168), DIM)
            text("username", 24, (300, 234), DIM)
            text("password", 24, (300, 344), DIM)
            self.draw_fields()
            text("new here? pick a name and a password, then create account", 20, (300, 446), DIM)
        elif scene == "lobby":
            text("play online", 64, (300, 100), kind="title")
            name = self.account["username"] if self.account else ""
            stats = ((self.profile or {}).get("games") or {}).get(GAME)
            line = f"signed in as {name}"
            if self.lobby_info:
                line += f"  ·  {self.lobby_info['rank']}"
            if stats and stats["played"]:
                line += f"  ·  rating {stats['rating']}  ·  #{stats['rank']}"
            text(line, 24, (300, 160), YELLOW)
            if self.lobby_info:
                text(self.crown_line(), 20, (300, 192), DIM)
                self.draw_lobby_card()
        elif scene == "join":
            text("join a friend", 64, (300, 120), kind="title")
            text("type the 4-letter code your friend sees", 24, (300, 190), DIM)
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
            y = {"account": 470, "lobby": 702, "profile": 690}.get(scene, 620)
            text(self.message, 24, (300, y), PINK if bad else DIM)

    def draw_lobby_card(self):
        """Under the buttons: a revenge challenge if there is one, else the goals."""
        ch = self.challenge()
        if ch:
            self.blit_text(f"{ch['from']} wants revenge", 26, (300, 604), YELLOW)
            return
        goals = (self.lobby_info or {}).get("goals") or []
        for k, (g, line) in enumerate(zip(goals, self.goal_lines())):
            y = 596 + k * 24
            surf = chalk.text(line, 20, YELLOW if g["done"] else DIM)
            rect = surf.get_rect(center=(300, y))
            self.canvas.blit(surf, rect)
            if g["done"]:
                x = rect.left - 22
                pg.draw.lines(self.canvas, YELLOW, False, [(x, y), (x + 5, y + 6), (x + 14, y - 7)], 3)

    def draw_waiting(self):
        text, v = self.blit_text, self.waiting or {}
        dots = "." * (int(self.t * 3) % 4)
        seats, people = v.get("seats", 2), self.people_waiting()
        waited = self.t - self.wait_since
        mode = f"mode: {modes.NAMES[self.online_mode()]}"     # a friend joining sees it when play starts
        if v.get("kind") == "room":
            text("share this code", 56, (300, 130), kind="title")
            text(v.get("code") or "", 130, (300, 265), YELLOW, "title")
            text("friends open Play Online, then Join a friend", 22, (300, 360), DIM)
            if v.get("host"):
                text(mode, 22, (300, 390), YELLOW)
        else:
            text("finding players" if seats > 2 else "finding an opponent", 56, (300, 130), kind="title")
            text(f"{int(waited)} s" + dots, 30, (300, 230), DIM)
            text(mode, 24, (300, 280), YELLOW)
        if seats > 2 or v.get("kind") == "room":
            text(f"{len(people)} of {seats} players here" + ("" if len(people) == seats else dots), 28, (300, 420))
            names = ", ".join("you" if p["seat"] == v.get("you") else p["username"] for p in people)
            for k, line in enumerate(chalk.wrap(names, 22, 500)):
                text(line, 22, (300, 458 + k * 28), DIM)
            if (v.get("host") and v.get("kind") == "quick" and len(people) >= 2 and waited < START_EARLY):
                text(f"in {int(START_EARLY - waited) + 1} s you can start with computers in the empty seats",
                     20, (300, 540), DIM)
            elif not v.get("host") and len(people) < seats:
                text("the first player can start early", 20, (300, 540), DIM)
        elif waited > PATIENCE:
            text("nobody else is around right now", 26, (300, 420))

    def draw_board_rows(self):
        rows, text = self.board_rows, self.blit_text
        if rows is None:
            return
        if not rows:
            text("no games played yet. be the first!", 26, (300, 300), DIM)
            return
        everyone = self.board_tab == "all"
        heads = ("#", "player", "wins" if everyone else "rating", "played" if everyone else "W-D-L")
        cols = (70, 110, 380, 500)
        for x, h in zip(cols, heads):
            surf = chalk.text(h, 22, DIM)
            self.canvas.blit(surf, surf.get_rect(midleft=(x, 250)) if x < 300 else surf.get_rect(center=(x, 250)))
        me = self.account["username"].lower() if self.account else None
        for k, row in enumerate(rows[:12]):
            y = 288 + k * 32
            color = YELLOW if row["username"].lower() == me else CHALK
            values = (str(row["rank"]), row["username"],
                      str(row["wins"] if everyone else row["rating"]),
                      str(row["played"]) if everyone else f"{row['wins']}-{row['draws']}-{row['losses']}")
            for x, value in zip(cols, values):
                surf = chalk.text(value, 24, color)
                self.canvas.blit(surf, surf.get_rect(midleft=(x, y)) if x < 300 else surf.get_rect(center=(x, y)))

    def draw_profile(self):
        p, text = self.profile, self.blit_text
        if not p:
            text("your profile", 64, (300, 110), kind="title")
            return
        text(p["username"], 64, (300, 84), YELLOW, "title")
        joined = p.get("joined") or ""
        if len(joined) >= 7:
            text(f"playing since {MONTHS[int(joined[5:7]) - 1]} {joined[:4]}", 22, (300, 130), DIM)
        if "xp" in p:
            self.draw_xp_bar(p["xp"])
        games = p.get("games") or {}
        for k, (key, title) in enumerate(GAME_NAMES):
            y = 256 + k * 62
            surf = chalk.text(title, 32, CHALK, "title")
            self.canvas.blit(surf, surf.get_rect(midleft=(70, y)))
            s = games.get(key)
            if s and s["played"]:
                line = f"rating {s['rating']}  ·  #{s['rank']}"
                sub = f"{s['wins']} won · {s['draws']} drawn · {s['losses']} lost · best streak {s['best_streak']}"
            else:
                line, sub = "not played yet", ""
            surf = chalk.text(line, 26, YELLOW if sub else DIM)
            self.canvas.blit(surf, surf.get_rect(midright=(530, y)))
            if sub:
                surf = chalk.text(sub, 20, DIM)
                self.canvas.blit(surf, surf.get_rect(midleft=(70, y + 26)))
        if "xp" in p:
            text("looks", 20, (300, 570), DIM)
            for look, open_, note in self.look_states():
                if not open_:
                    button = next(b for b in self.buttons if b.label == look)
                    text(note.replace("opens ", ""), 18, (button.rect.centerx, button.rect.bottom + 14), DIM)

    def draw_xp_bar(self, xp):
        """Rank, XP, and a bar to the next rank."""
        floor = max(t for t, _ in progress.RANKS if t <= xp)
        nxt = progress.next_rank(xp)
        self.blit_text(f"{progress.rank(xp)}  ·  {xp} xp", 28, (300, 166), YELLOW)
        bar = pg.Rect(150, 190, 300, 10)
        pg.draw.rect(self.canvas, DIM, bar, 2, border_radius=5)
        done = 1.0 if not nxt else (xp - floor) / (nxt[1] - floor)
        if done > 0:
            pg.draw.rect(self.canvas, YELLOW, (bar.x, bar.y, max(6, round(bar.w * done)), bar.h), border_radius=5)
        self.blit_text(f"{nxt[1] - xp} xp to {nxt[0]}" if nxt else "top rank", 18, (300, 216), DIM)

    def draw_online_chips(self):
        """3-4 players: one name per player along the top, the clock top right."""
        m, v = self.match, self.match.view
        live = m.phase in ("play", "live")
        if m.phase != "over" and v:
            chips = []
            for p in v["players"]:
                name = m.seat_names[p["seat"]]
                won = (v["state"].get("wins") or {}).get(str(p["seat"]), 0)
                resting = not p["out"] and m.inround and p["seat"] not in m.inround
                sub = ("out" if p["out"] else "out this round" if resting else
                       "computer" if p["bot"] else str(p["rating"]))
                if won:
                    sub += f" · won {won}"
                chips.append((p["mark"], name, sub, bool(p["out"]) or resting))
            turn = v["state"]["marks"].get(str(v["turn"])) if live and v["turn"] else None
            self.draw_chips(chips, turn)
        self.canvas.blit(self.pause_icon, (276, 26))
        self.blit_text(f"round {m.srv_round} · {modes.NAMES.get(m.rmode, '')}", 22, (125, 50), DIM)
        if live and m.deadline is not None and v and v["turn"]:
            left = self.clock_left()
            self.blit_text(f"0:{left:02d}", 30, (530, 50), PINK if left <= 3 and v["turn"] == m.you else DIM)
        if self.poll_fails >= 3:
            self.blit_text("reconnecting...", 22, (90, 80), PINK)

    def draw_online_header(self):
        c, m = self.canvas, self.match
        if m.players > 2:
            self.draw_online_chips()
            self.draw_floating_stickers()
            return
        mine, theirs = getattr(m, "mine", "X"), getattr(m, "theirs", "O")
        opp = getattr(m, "opponent", None) or {"username": "...", "rating": 1000}
        live = m.phase in ("play", "live")
        v = m.view
        for name, seat, mark, anchor, x in (("you", m.you, mine, "topleft", 42),
                                            (opp["username"], m.them_seat, theirs, "topright", 558)):
            size = 38
            label = chalk.text(name, size, m.colors[mark], "title")
            while label.get_width() > 215 and size > 22:     # long names must not cover the pause button
                size -= 4
                label = chalk.text(name, size, m.colors[mark], "title")
            rect = label.get_rect(**{anchor: (x, 22 + (38 - size) // 2)})
            c.blit(label, rect)
            if live and m.turn == mark:
                pg.draw.line(c, m.colors[mark], (rect.left + 2, rect.bottom + 2), (rect.right - 2, rect.bottom + 1), 3)
            sub = chalk.text(self.header_sub(seat), 20, DIM)
            c.blit(sub, sub.get_rect(**{anchor: (x, rect.bottom + 6)}))
        c.blit(self.pause_icon, (276, 26))
        if live and m.deadline is not None:
            left = self.clock_left()
            self.blit_text(f"0:{left:02d}", 30, (300, 104), PINK if left <= 3 and m.turn == mine else DIM)
        if self.poll_fails >= 3:
            self.blit_text("reconnecting...", 22, (300, 140), PINK)
        elif m.phase != "over" and v:
            wins = v["state"].get("wins") or {}
            line = f"round {m.srv_round} · {modes.NAMES.get(m.rmode, '')}"
            if wins and m.them_seat:
                line += f"   {wins.get(str(m.you), 0)} - {wins.get(str(m.them_seat), 0)}"
            self.blit_text(line, 22, (300, 140), DIM)
            h2h = self.h2h_line()
            if h2h:
                self.blit_text(h2h, 20, (300, 164), DIM)
        self.draw_floating_stickers()

    def clock_left(self):
        """Whole seconds left to move. The server allows GRACE more for slow connections, and
        the clock waits at full while a new round is being drawn."""
        m = self.match
        left = max(0, math.ceil(m.deadline - self.now - modes.GRACE))
        return min(left, modes.clock(m.rmode))

    def draw_online_footer(self):
        m = self.match
        if m.phase == "over":
            # the result sits between the names and the board; the buttons go under the board
            v = m.view
            color = m.colors[m.mine] if m.banner == "you win!" else DIM if m.banner == "it's a draw" else PINK
            self.blit_text(m.banner, 46, (300, 112), color, "title")
            note = f"{m.reason}  ·  {m.hint}" if m.reason else m.hint
            people = [p for p in v["players"] if not p["bot"] and p["out"] != "resign"] if v else []
            asked = [p for p in people if p["rematch"] and p["seat"] != m.you]
            if m.me["rematch"]:
                note = "waiting for them to say yes..." if m.players == 2 else \
                    f"{len(asked) + 1} of {len(people)} want a rematch..."
            elif asked:
                note = (f"{m.seat_names[asked[0]['seat']]} wants a rematch!" if len(people) == 2
                        else f"{len(asked)} of {len(people)} want a rematch!")
            elif m.note:
                note = m.note
            self.blit_text(note, 22, (300, 156), YELLOW if "rematch" in note else DIM)
            cheers = getattr(m, "cheers", [])
            if len(cheers) > 3:
                cheers = cheers[:2] + [f"and {len(cheers) - 2} more"]
            for k, line in enumerate(cheers):
                self.blit_text(line, 22, (300, 738 + k * 22), YELLOW)
        elif m.phase == "roundover":
            color = (m.colors[m.mine] if m.banner.startswith("you") else DIM if m.banner.endswith("draw")
                     else PINK)
            self.blit_text(m.banner, 40, (300, 684), color, "title")
        elif m.phase in ("play", "live", "anim"):
            self.draw_sticker_row()
            if m.phase == "play" and m.is_ultimate:
                free = m.forced is None or m.won[m.forced]
                self.blit_text("any open board" if free else "play in the lit board", 22, (300, 722), DIM)
            if m.note and self.now < m.note_until:
                self.blit_text(m.note, 26, (300, 686), PINK)
            elif m.move_call:
                self.blit_text("sending...", 30, (300, 686), DIM)
            elif m.phase == "play":
                self.blit_text("your move", 30, (300, 686), m.colors[m.mine])
            elif m.view and m.view["status"] == "playing" and m.me["out"]:
                self.blit_text("you're out: watching the rest play", 26, (300, 686), DIM)
            elif m.view and m.view["status"] == "playing":
                self.blit_text(f"{self.turn_name()} is thinking" + "." * (int(self.t * 3) % 4), 28,
                               (300, 686), DIM)

