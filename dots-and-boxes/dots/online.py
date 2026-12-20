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

from . import boards, logic, paper, store
from .paper import INK, PENCIL, RED, ACCENT
from engine.textinput import Field, Fields
from .ui import INK as COLOR, Button

GAME = "dots"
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
        self.online_board = self.data["options"].get("online_board", "classic")   # the board you ask for
        self.online_best = 1                                                        # rooms: best of 1, 3 or 5
        rng = random.Random(61)
        self.field_box = {}
        for size in ((340, 54), (220, 76)):
            self.field_box[size] = paper.drawn(paper.box(pg.Rect((12, 12), size), INK, 3, rng),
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
            if self.online_board not in boards.available(self.players, "room"):
                self.online_board = "classic"
            choice = [Button(self.online_board_label(), (215, 292), self.next_online_board, size=(250, 46), seed=86),
                      Button(f"best of {self.online_best}", (465, 292), self.next_online_best, size=(170, 46),
                             seed=87)]
            return self.player_buttons(232, "lobby") + choice + [
                Button(label, (300, 356 + k * 58), action, size=(340, 48), seed=80 + k)
                for k, (label, action) in enumerate(items)] + [back_menu]
        if scene == "join":
            self.fields = Fields([Field("code", (190, 280, 220, 76), "code", 4)])
            return [Button("join", (300, 450), self.join, size=(240, 54), seed=91), back_lobby]
        if scene == "waiting":
            return self.waiting_buttons()
        if scene == "leaderboard":
            self.board_rows = None
            self.load_board(self.board_tab)
            return [Button("Dots & Boxes", (190, 195), lambda: self.load_board(GAME), size=(200, 48), seed=101),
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

    def online_board_label(self):
        return f"board: {boards.NAMES[self.online_board]}"

    def next_online_board(self):
        choices = boards.available(self.players, "room")
        k = choices.index(self.online_board) if self.online_board in choices else -1
        self.online_board = choices[(k + 1) % len(choices)]
        self.data["options"]["online_board"] = self.online_board
        store.save(self.data)
        self.relabel(self.next_online_board, self.online_board_label())

    def next_online_best(self):
        self.online_best = {1: 3, 3: 5, 5: 1}[self.online_best]
        self.relabel(self.next_online_best, f"best of {self.online_best}")

    def relabel(self, action, label):
        for button in self.buttons:
            if button.action == action:
                button.label = label

    def quick_match(self):
        # quick match has classic and the board of the week; any other board is for rooms
        mode = self.online_board if self.online_board in boards.available(self.players, "quick") else "classic"
        self.send("games_quick_match", self.got_table, p_token=self.token(), p_game=GAME, p_seats=self.players,
                  p_mode=mode)

    def invite(self):
        self.send("games_create_room", self.got_table, p_token=self.token(), p_game=GAME, p_seats=self.players,
                  p_mode=self.online_board, p_best=self.online_best)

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
        m.loaded, m.misses, m.dc = None, 0, False   # (match, round) on the page; my missed turns; a double box
        self.apply_view(view)
        self.begin_round()                         # again, now with the server's page

    def apply_view(self, view):
        m = self.match
        if view["id"] != m.id or view["version"] < m.version:
            return
        if view["version"] > m.version:
            ms = view["ms_left"]
            m.deadline = None if ms is None else self.now + ms / 1000
        m.version, m.view, m.you = view["version"], view, view["you"]   # seats change on a rematch
        st = view["state"]
        miss = (st.get("miss") or {}).get(str(m.you), 0)
        if miss > m.misses and view["status"] == "playing":
            self.call(f"time's up: a line was drawn for you ({miss} of {boards.MISSES})", 3.0)
        m.misses = miss
        marks = st["marks"]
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
                and not m.me["out"] and m.phase in ("live", "play", "blot"))

    def turn_name(self):
        m = self.match
        return m.seat_names.get(m.view["turn"], "?") if m.view and m.view["turn"] else ""

    def update_online_match(self):
        """Runs every frame of an online match, after the paper has been drawn."""
        m = self.match
        v = m.view
        if m.phase == "between":                  # the last round's page, then the eraser
            if self.now >= m.wait_until:
                m.phase, m.erase_at = "erase", self.now
                self.sounds.play("erase")
            return
        if v and m.phase in ("live", "play", "blot"):
            st = v["state"]
            key = (v["id"], st.get("round", 1))
            if m.loaded != key:
                if m.loaded and m.loaded[0] == v["id"] and st.get("prev") and v["status"] == "playing":
                    self.show_prev(st)            # a series moved on to its next board
                else:
                    self.begin_round(fast=True)
                return
            if not self.ink.busy():
                self.read_state(st)
                self.sync_board(st)
                if v["status"] == "over" and not self.ink.busy():
                    self.finish_online()
                    return
        if m.phase in ("live", "play", "blot"):
            if self.my_turn():
                m.phase = "blot" if v["state"].get("phase") == "blot" else "play"
            else:
                m.phase, m.armed = "live", None
            if v and v["turn"]:
                m.turn = v["state"]["marks"][str(v["turn"])]
        elif m.phase == "over" and v and v.get("next_match"):
            self.watch = v["next_match"]
            m.id, m.version, m.view, m.finished, m.note = v["next_match"], -1, None, False, ""
            m.round += 1
            self.poll_at = 0.0
            m.phase, m.erase_at = "erase", self.now
            self.sounds.play("erase")

    def load_round(self):
        """The server's new page: its size, cut boxes and pre-drawn lines (the rest is drawn as it comes)."""
        m = self.match
        v = getattr(m, "view", None)
        if not v:
            m.lines, m.boxes = [""] * logic.edge_count(m.n), [""] * (m.n * m.n)
            return
        st = v["state"]
        m.n = st["n"]
        m.lines = [logic.BLOCK if ch == "#" else logic.INKED if ch == "~" else "" for ch in st["lines"]]
        m.boxes = [logic.BLOCK if ch == "#" else "" for ch in st["boxes"]]
        m.loaded, m.dc = (v["id"], st.get("round", 1)), False
        rmode = st.get("rmode", "classic")
        if rmode != "classic":
            self.show_card(rmode, first_time=True)

    def read_state(self, st):
        """This round's points, marks, tools and the secrets the server shows only you."""
        m = self.match
        marks, mine = st["marks"], m.view.get("mine") or {}
        m.gold, m.hl = set(st.get("gold") or ()), set(st.get("hl") or ())
        m.misere = bool(st.get("misere"))
        m.tools = {marks[s]: dict(t) for s, t in (st.get("tools") or {}).items()}
        m.cards = {m.mine: list(mine["cards"])} if mine.get("cards") else {}
        m.blots = {m.mine: mine["blot"]} if mine.get("blot") is not None else {}
        m.done_cards = {mark: [] for mark in m.marks}
        for s, done in (st.get("cards_done") or {}).items():
            m.done_cards[marks[s]] = list(done)
        self.score_all()

    def ink_of(self, ch, marks):
        """A server character as this side's mark: a seat's ink, cut, pre-drawn or blotted."""
        return {"#": logic.BLOCK, "~": logic.INKED, "x": boards.BLOT}.get(ch) or marks[ch]

    def show_prev(self, st):
        """The round that just ended, every secret shown, for a moment before the new page."""
        m, prev, marks = self.match, st["prev"], st["marks"]
        m.n = prev["n"]
        m.lines = ["" if ch == "." else self.ink_of(ch, marks) for ch in prev["lines"]]
        m.boxes = ["" if ch == "." else self.ink_of(ch, marks) for ch in prev["boxes"]]
        m.gold, m.hl = set(prev.get("gold") or ()), set(prev.get("hl") or ())
        m.blots = {marks[s]: b for s, b in (prev.get("blots") or {}).items()}
        m.cards = {marks[s]: list(c) for s, c in (prev.get("cards") or {}).items()}
        m.done_cards = {mark: [] for mark in m.marks}
        for s, done in (prev.get("cards_done") or {}).items():
            m.done_cards[marks[s]] = list(done)
        m.cut = logic.BLOCK in m.boxes
        if m.cut:
            self.page_dots = self.dots_for(m)
        self.repaint()
        self.score_all()
        self.call(self.round_words(prev.get("winner") or 0, prev.get("round", 1), st), 3.0)
        m.phase, m.wait_until, m.armed = "between", self.now + 2.2, None

    def team_of(self, seat):
        return (seat - 1) % 2 + 1

    def round_words(self, winner, r, st):
        m = self.match
        if not winner:
            return f"round {r} is a draw"
        if st.get("teams"):
            return f"your team takes round {r}" if winner == self.team_of(m.you) else f"team {winner} takes round {r}"
        return f"you take round {r}" if winner == m.you else f"{m.seat_names.get(winner, '?')} takes round {r}"

    def sync_board(self, state):
        """Draw the lines and boxes the server has that this screen does not yet."""
        m = self.match
        lines, boxes, marks = state["lines"], state["boxes"], state["marks"]
        if any(ch == "." and have for ch, have in zip(lines, m.lines)):
            self.redraw_board(state)           # a move of ours was refused, or a line was rubbed out
            return
        start, took = self.now, False
        for e, ch in enumerate(lines):
            if ch != "." and not m.lines[e]:
                m.lines[e] = self.ink_of(ch, marks)
                if m.lines[e] in COLOR:
                    self.draw_line(e, m.lines[e], start)
                    start += 0.2
        for b, ch in enumerate(boxes):
            if ch != "." and not m.boxes[b]:
                m.boxes[b] = self.ink_of(ch, marks)
                self.colour_box(b, m.boxes[b], start)
                if m.boxes[b] != boards.BLOT:
                    took = True
                    m.again_mark, m.again_until = m.boxes[b], self.now + 1.6
        self.score_all()
        if not all(m.boxes):
            if not m.safe_gone and not boards.safe_count(m.lines, m.boxes, m.n):
                m.safe_gone = True
                self.call("no safe lines left")
            dc = boards.double_cross(m.lines, m.boxes, m.n)
            if dc and not m.dc and took:
                self.call("double-cross!")
            m.dc = dc

    def again_words(self):
        """What to say after someone takes a box and moves again."""
        m = self.match
        seat = m.marks.index(m.again_mark) + 1
        return "a box! go again" if seat == m.you else f"{m.seat_names.get(seat, '?')} goes again"

    def redraw_board(self, state):
        m = self.match
        marks = state["marks"]
        m.lines = ["" if ch == "." else self.ink_of(ch, marks) for ch in state["lines"]]
        m.boxes = ["" if ch == "." else self.ink_of(ch, marks) for ch in state["boxes"]]
        self.repaint()
        self.score_all()

    def place_online(self, edge):
        m = self.match
        if not self.my_turn() or m.lines[edge]:
            return
        m.lines[edge] = m.mine
        self.draw_line(edge, m.mine)
        self.send_move({"edge": edge})

    def blot_online(self, box):
        """Ink blots: your secret box, before the first line."""
        m = self.match
        if not self.my_turn() or m.phase != "blot" or m.boxes[box]:
            return False
        m.blots = {m.mine: box}
        self.sounds.play("click")
        self.send_move({"blot": box})
        return True

    def tool_online(self, kind, target):
        """Your eraser (a line) or highlighter (a box): neither ends your move."""
        m = self.match
        if not self.my_turn() or m.phase != "play" or not m.tools.get(m.mine, {}).get(kind):
            return False
        if kind == "highlight":
            if m.boxes[target] or target in m.gold or target in m.hl:
                return False
        elif m.lines[target] in ("", logic.BLOCK) or any(
                m.boxes[b] and m.boxes[b] != logic.BLOCK for b in logic.boxes_of(target, m.n)):
            return False
        m.tools[m.mine][kind], m.armed = False, None
        self.sounds.play("erase" if kind == "eraser" else "click")
        self.send_move({"tool": kind, ("edge" if kind == "eraser" else "box"): target})
        return True

    def send_move(self, move):
        m = self.match
        m.note = ""
        m.move_call = net.rpc("games_move", p_token=self.token(), p_match=m.id, p_move=move, timeout=POLL_TIMEOUT)
        m.phase = "live"

    def finish_online(self):
        m = self.match
        m.finished = True
        self.online_over()

    def online_over(self):
        m, v = self.match, self.match.view
        st = v["state"]
        winner, teams = v["winner"], bool(st.get("teams"))
        mine = self.team_of(m.you) if teams else m.you
        who = "draw" if winner == 0 else "me" if winner == mine else "them"
        them = m.opponent["username"] if m.players == 2 else m.seat_names.get(winner, "")
        if teams and winner:
            them = " & ".join(m.seat_names.get(s, "?") for s in (winner, winner + 2))
        prev = st.get("prev")
        if prev and prev.get("round") == st.get("round", 1):    # the last round's secrets, for everyone
            marks = st["marks"]
            m.blots = {marks[s]: b for s, b in (prev.get("blots") or {}).items()}
            m.cards = {marks[s]: list(c) for s, c in (prev.get("cards") or {}).items()}
        m.score[who] += 1
        if winner:
            m.wins[m.seat_names[winner]] = m.wins.get(m.seat_names[winner], 0) + 1
        m.phase = "over"
        reason = v["end_reason"]
        if who == "draw":
            m.banner = "it's a draw"
            self.sounds.play("draw")
        elif who == "me":
            m.banner = "your team wins!" if teams else "you win!"
            self.sounds.play("win")
            self.shake = 0.25
        else:
            m.banner = f"{them} win" if teams else f"{them} wins"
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
        parts = []
        best = v.get("best") or st.get("best") or 1
        if best > 1:
            wins = st.get("wins") or {}
            keys = ["1", "2"] if teams else [str(p["seat"]) for p in v["players"]]
            keys.sort(key=lambda k: k != str(mine))           # yours first
            parts.append("series " + "-".join(str(wins.get(k, 0)) for k in keys))
        if teams:
            parts.append("team games are not rated")
        else:
            delta = m.me["delta"] or 0
            parts.append(f"rating {delta:+d}  ->  {v['rating']}")
        m.hint = "  ·  ".join(parts)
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
            surf = paper.text(shown, size, ACCENT if f.kind == "code" else INK,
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
            text(line, 24, (300, 164), ACCENT)
            text(f"quick match: classic or this week's {boards.NAMES[boards.week_mode()]}", 20, (300, 192), PENCIL)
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
        if seats > 2 or v.get("kind") == "room":
            text(f"{len(people)} of {seats} players here" + ("" if len(people) == seats else dots), 28, (300, 420))
            names = ", ".join("you" if p["seat"] == v.get("you") else p["username"] for p in people)
            for k, line in enumerate(paper.wrap(names, 22, 500)):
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
            surf = paper.text(h, 22, PENCIL)
            self.canvas.blit(surf, surf.get_rect(midleft=(x, 250)) if x < 300 else surf.get_rect(center=(x, 250)))
        me = self.account["username"].lower() if self.account else None
        for k, row in enumerate(rows[:12]):
            y = 288 + k * 32
            color = ACCENT if row["username"].lower() == me else INK
            values = (str(row["rank"]), row["username"],
                      str(row["wins"] if everyone else row["rating"]),
                      str(row["played"]) if everyone else f"{row['wins']}-{row['draws']}-{row['losses']}")
            for x, value in zip(cols, values):
                surf = paper.text(value, 24, color)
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
            surf = paper.text(title, 32, INK, "title")
            self.canvas.blit(surf, surf.get_rect(midleft=(70, y)))
            s = games.get(key)
            if s and s["played"]:
                line = f"rating {s['rating']}  ·  #{s['rank']}"
                sub = f"{s['wins']} won · {s['draws']} drawn · {s['losses']} lost · best streak {s['best_streak']}"
            else:
                line, sub = "not played yet", ""
            surf = paper.text(line, 26, ACCENT if sub else PENCIL)
            self.canvas.blit(surf, surf.get_rect(midright=(530, y)))
            if sub:
                surf = paper.text(sub, 20, PENCIL)
                self.canvas.blit(surf, surf.get_rect(midleft=(70, y + 30)))

    def draw_online_chips(self):
        """One name per player along the top, the clock top right."""
        m, v = self.match, self.match.view
        live = m.phase in ("play", "live")
        if m.phase != "over" and v:
            st = v["state"]
            unit = "boxes" if st.get("rmode", "classic") == "classic" else "points"
            series = (v.get("best") or 1) > 1
            chips = []
            for p in v["players"]:
                name = m.seat_names[p["seat"]]
                sub = f'{m.taken.get(p["mark"], 0)} {unit} · '
                if st.get("teams"):
                    sub += "out" if p["out"] else f"team {self.team_of(p['seat'])}"
                else:
                    sub += "out" if p["out"] else "computer" if p["bot"] else str(p["rating"])
                won = (st.get("wins") or {}).get(str(p["seat"]), 0) if series else m.wins.get(name)
                if won:
                    sub += f" · won {won}"
                chips.append((p["mark"], name, sub, bool(p["out"])))
            turn = st["marks"].get(str(v["turn"])) if live and v["turn"] else None
            self.draw_chips(chips, turn)
        self.canvas.blit(self.pause_icon, (276, 26))
        top, board = self.series_parts()
        self.blit_text(top, 22 if board else 24, (120, 40 if board else 50), PENCIL)
        if board:
            self.blit_text(board, 20, (120, 64), PENCIL)
        if live and m.deadline is not None and v and v["turn"]:
            left = max(0, math.ceil(m.deadline - self.now))
            hurry = left <= 5 and v["turn"] == m.you
            self.blit_text(f"{left // 60}:{left % 60:02d}", 30, (530, 50), RED if hurry else PENCIL)
        if self.poll_fails >= 3:
            self.blit_text("reconnecting...", 22, (500, 80), RED)

    def series_parts(self):
        """("round 2 · best of 3", "gold boxes"): the round, the series and the board, for the header."""
        m = self.match
        v = m.view or {}
        st = v.get("state") or {}
        best = v.get("best") or st.get("best") or 1
        top = f"round {st.get('round', 1)} · best of {best}" if best > 1 else f"round {m.round}"
        rmode = st.get("rmode", "classic")
        board = boards.NAMES["teams"] if st.get("teams") else "" if rmode == "classic" else boards.NAMES[rmode]
        return top, board

    def series_line(self):
        return " · ".join(part for part in self.series_parts() if part)

    def draw_online_header(self):
        self.draw_online_chips()

    def draw_online_footer(self):
        m = self.match
        if m.phase == "over":
            # the result sits between the names and the board; the buttons go under the board
            v = m.view
            color = (COLOR[m.mine] if m.banner in ("you win!", "your team wins!")
                     else PENCIL if m.banner == "it's a draw" else RED)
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
            self.blit_text(note, 22, (300, 156), ACCENT if "rematch" in note else PENCIL)
        elif m.phase in ("play", "live", "anim", "blot", "between"):
            blots = m.view and m.view["state"].get("phase") == "blot"
            if m.note:
                self.blit_text(m.note, 26, (300, 686), RED)
            elif m.move_call:
                self.blit_text("sending...", 30, (300, 686), PENCIL)
            elif self.now < m.callout_until:
                self.blit_text(m.callout, 28, (300, 686), ACCENT)
            elif m.phase == "between":
                pass
            elif m.phase == "blot":
                self.blit_text("tap a box to blot it (only you see it)", 28, (300, 686), COLOR[m.mine])
            elif m.armed:
                self.blit_text("tap a line to rub out" if m.armed == "eraser" else "tap an open box to highlight",
                               28, (300, 686), ACCENT)
            elif self.now < m.again_until and m.view and m.view["status"] == "playing":
                self.blit_text(self.again_words(), 30, (300, 686), COLOR[m.again_mark])
            elif m.phase == "play":
                self.blit_text("your move", 30, (300, 686), COLOR[m.mine])
            elif m.view and m.view["status"] == "playing" and m.me["out"]:
                self.blit_text("you're out: watching the rest play", 26, (300, 686), PENCIL)
            elif m.view and m.view["status"] == "playing":
                doing = "is picking a blot" if blots else "is thinking"
                self.blit_text(f"{self.turn_name()} {doing}" + "." * (int(self.t * 3) % 4), 28,
                               (300, 686), PENCIL)

