"""The Safecracker Duel on screen, against a computer character or online.

Mixed into App (game.py). `match.board` is the public state being shown and
`match.own` what only you may see; both have the same shape whether they come
from duel.py here or from the server, so everything below them is shared.
"""
import math

import pygame as pg

from engine import roundcard as rc
from engine import net

from . import duel, duelbot, duelreview, look, store
from .look import ACCENT, BRASS, BRASS_DARK, GREEN, INK, PAPER, PENCIL, RED, STEEL
from .ui import Button, key_at

GOLD, SILVER = (255, 198, 64), (200, 208, 218)
CHARACTERS = [("forgetful", "Forgetful", "goes by its last two clues"),
              ("logical", "Logical", "uses every clue, guesses well"),
              ("trickster", "Trickster", "logical, and it bluffs")]
HELP = ["Both of you hide a code: four different digits. Each turn, both guess the other's code or ask one of "
        "the three questions, at the same time. Gold: right digit, right place. Silver: right digit, wrong place.",
        "Seven moves, three of them questions at most. Crack it first; on the same turn, fewer questions wins.",
        "One trick a round: fake their next hint, or move your lock to a code that still fits what they know. "
        "Think a hint is fake? Call liar: wrong costs you a move."]
CARD_RECTS = [pg.Rect(18 + k * 190, 398, 184, 46) for k in range(3)]
TRICK_RECT, LIAR_RECT = pg.Rect(16, 494, 170, 36), pg.Rect(414, 494, 170, 36)
HELP_SPOT = (540, 726)
SHOW = 1.3                          # seconds a turn is shown before the next begins
THINK = (1.5, 4.0)                  # seconds the computer takes over a move


def row_rect(side, i):
    """One line of "your tries" (mine) or "on your safe" (theirs)."""
    return pg.Rect(14 if side == "mine" else 306, 192 + i * 26, 280, 25)


def strip_rect(digit):
    return pg.Rect(123 + digit * 36, 456, 30, 28)


class DuelMixin:

    # ---------------------------------------------------------- the match

    def begin_duel(self, state=None):
        """A new match: against the computer, or the state an online one starts with."""
        m = self.match
        m.duel, m.phase, m.entry, m.end = True, "live", "", None
        m.ask = m.armed = m.pick = m.out = m.full = None
        m.menu, m.crossed, m.bot_at, m.fits = [], set(), 0.0, []
        self.sounds.music("play")
        if state is None:
            m.full = duel.new_match(3, self.rng)
            m.seat_names = {1: "you", 2: dict((k, n) for k, n, _ in CHARACTERS)[m.level]}
            self.duel_round()
        else:
            m.state = m.board = state
            m.own = (m.view.get("mine") if m.view else None) or {}
        if not self.data["options"].get("seen_duel"):
            self.duel_help()

    def duel_round(self):
        """Against the computer: the next round begins with both hiding a code."""
        m = self.match
        m.end, m.out, m.round_at = None, None, self.now
        m.entry, m.ask, m.armed, m.pick, m.crossed = "", None, None, None, set()
        duel.hide(m.full, 2, self.rng.choice(duel.CODES))
        self.duel_sync()
        self.duel_clock(duel.HIDE_TIME)
        self.sounds.play("clunk")

    def duel_sync(self):
        m = self.match
        m.state = m.board = duel.public(m.full)
        m.own = duel.mine(m.full, m.you)
        m.phase = "play" if self.duel_can_act() else "live"

    def duel_clock(self, seconds):
        m = self.match
        m.clock_left, m.bot_at = float(seconds), self.now + self.rng.uniform(*THINK)

    def duel_can_act(self):
        m = self.match
        b = m.board
        if m.mode == "online" and (m.move_call or m.view["status"] != "playing" or m.me["out"]):
            return False
        return m.you not in b["locked"] and (b["phase"] == "hide" or b["phase"] == "play" and b["left"][str(m.you)] > 0)

    def duel_send(self, move):
        """A move of yours: {"hide"}, {"guess"} or {"ask"} with perhaps a "trick", or {"liar"}."""
        m = self.match
        if m.mode == "online":
            m.move_call = net.rpc("games_move", p_token=self.token(), p_match=m.id, p_move=move, timeout=4)
            m.phase = "live"
            return True
        try:
            if "hide" in move:
                duel.hide(m.full, m.you, move["hide"])
                self.duel_clock(duel.TURN_TIME)
            elif "liar" in move:
                right = duel.liar(m.full, m.you, move["liar"])
                self.duel_called(right)
            else:
                duel.lock_in(m.full, m.you, move)
        except duel.Refused as e:
            m.note = str(e)
            self.sounds.play("draw")
            return False
        self.duel_sync()
        return True

    def duel_called(self, right):
        m = self.match
        m.flash = "liar! here is the true hint" if right else "that hint was true: a move is gone"
        m.flash_color, m.flash_until = ACCENT if right else RED, self.now + 2.5
        self.sounds.play("win" if right else "lose")

    def update_duel(self, dt):
        """Every frame against the computer."""
        m = self.match
        if m.phase in ("cracked", "over") or m.pick == "help":
            return
        if m.phase == "anim":
            if self.now >= m.wait_until:
                self.duel_shown()
            return
        d = m.full
        if self.now >= m.bot_at and d["phase"] == "play" and 2 not in d["locked"] and d["left"]["2"]:
            self.duel_bot()
        m.clock_left = max(0.0, m.clock_left - dt)
        out = []
        if not m.clock_left:
            hiding = d["phase"] == "hide"
            out = duel.time_up(d, self.rng)
            m.note = "out of time: a code was picked for you" if hiding else ""
            m.entry = ""
            if hiding:
                self.duel_clock(duel.TURN_TIME)
        if duel.ready(d):
            m.out = duel.settle(d, self.rng, round(self.now - m.round_at))
            if out:
                m.out["timeout"] = True
            self.duel_sync()
            self.duel_reveal("round" in m.out)
        else:
            self.duel_sync()

    def duel_bot(self):
        m = self.match
        d, seat = m.full, 2
        i = duelbot.suspect(duel.public(d), duel.mine(d, seat), seat) if m.level == "trickster" else None
        if i is not None:
            if duel.liar(d, seat, i):
                m.flash, m.flash_color, m.flash_until = f"{m.seat_names[2]} called your bluff!", RED, self.now + 2.5
            if not d["left"]["2"]:
                return
        duel.lock_in(d, seat, duelbot.choose(m.level, duel.public(d), duel.mine(d, seat), seat, self.rng))
        self.sounds.play("tick")

    def duel_reveal(self, ended):
        """Show what both did this turn. After the last turn the finished round stays on screen."""
        m = self.match
        if ended:
            rev = m.state["reveal"]
            m.board = dict(m.board, tries=rev["tries"], phase="done", locked=[], round=rev["round"])
            m.own = {"code": rev["codes"][str(m.you)], "answers": rev["answers"][str(m.you)],
                     "trick": rev["tricks"].get(str(m.you)), "move": None}
        m.entry, m.ask, m.pick = "", None, None
        if m.armed and (m.own["trick"] or m.armed != "fake"):   # used, or a code that may no longer fit
            m.armed = None
        tries = m.board["tries"][str(m.you)]
        if tries:
            m.flash, m.flash_color = self.duel_words(tries[-1], len(tries) - 1), INK
            m.flash_until = self.now + 2.5
        m.phase, m.wait_until = "anim", self.now + SHOW
        self.sounds.play("clunk")

    def duel_words(self, t, i):
        if t["k"] == "miss":
            return "too slow: a move is gone"
        if t["k"] == "ask":
            return f"{duel.CARDS[t['q']]}: {self.duel_answer(t['q'], self.match.own['answers'][str(i)])}"
        return f"{t['g']}: cracked!" if t["h"] == [4, 0] else f"{t['g']}: {t['h'][0]} gold, {t['h'][1]} silver"

    @staticmethod
    def duel_answer(card, told):
        """odd/even and up/down answers are spelled in letters by the rules; say them plainly."""
        if card in ("parity", "climb"):
            return " ".join({"o": "odd", "e": "even", "u": "up", "d": "down"}[x] for x in told)
        return told

    def duel_shown(self):
        """The turn has been seen: on to the next, or the round card, or the match card."""
        m = self.match
        out = m.out or {}
        if out.get("timeout"):
            self.duel_finish(2, "you ran out of time")
        elif "match" in out:
            self.duel_finish(out["match"])
        elif "round" in out:
            self.duel_round_card(self.duel_round)
        else:
            self.duel_clock(duel.TURN_TIME)
            self.duel_sync()

    def duel_round_card(self, action):
        m = self.match
        rev, them = m.state["reveal"], duel.other(m.you)
        win = rev["winner"]
        m.phase = "cracked"
        tone = "win" if win == m.you else "lose" if win else "draw"
        title = "drawn round" if not win else ("you " if win == m.you else f"{m.seat_names[win]} ") + (
            "cracked it!" if rev["why"] == "crack" else "won it" if win == m.you else "wins it")
        rounds = m.state["rounds"]
        self.make_card(title, tone, [("next round", action)],
                       score=[m.state["wins"][str(m.you)], m.state["wins"][str(them)]],
                       gained=None if not win else 0 if win == m.you else 1,
                       stats=self.duel_stats(rounds[-1:], win, [r["w"] for r in rounds]), gold=self.duel_gold(rev),
                       lines=duelreview.lines(rev, m.you, m.seat_names, self.rng))
        self.sounds.play({"win": "win", "lose": "lose", "draw": "draw"}[tone])
        self.shake = 0.2 if win else 0.0

    def duel_stats(self, rounds, winner, winners):
        me = str(self.match.you)
        return [("your moves", str(sum(r["mv"].get(me, 0) for r in rounds))),
                ("questions", str(sum(r["asks"].get(me, 0) for r in rounds))),
                ("time", rc.clock(sum(r["s"] for r in rounds))),
                ("wins in a row", str(rc.in_a_row(winners, winner) if winner else 0))] if rounds else []

    def duel_gold(self, rev):
        me = str(self.match.you)
        if rev["winner"] != self.match.you or rev["tries"][me][-1].get("h") != [4, 0]:
            return ""
        moves = len(rev["tries"][me])
        new = rc.beats(self.data["options"], "fewest_moves", moves, low=True)
        store.save(self.data)
        return f"cracked in fewest moves yet: {moves}" if new else ""

    def duel_match_lines(self):
        """The last round's story, if that is how the match ended."""
        m = self.match
        rev = m.state.get("reveal")
        ended_here = rev and m.board["phase"] == "done" and rev["round"] == m.board["round"]
        return duelreview.lines(rev, m.you, m.seat_names, self.rng) if ended_here else []

    def duel_finish(self, winner, reason=""):
        """A match against the computer is over."""
        m = self.match
        m.phase = "over"
        tone = "win" if winner == m.you else "lose" if winner else "draw"
        m.banner = {"win": "you win the match!", "lose": f"{m.seat_names[2]} wins the match", "draw": "it's a draw"}[tone]
        best = store.record(self.data, m.level, {"win": "win", "lose": "loss", "draw": "draw"}[tone])
        gold = f"new best: {self.data['streak']} wins in a row!" if best and self.data["streak"] >= 2 else ""
        store.save(self.data)
        self.sounds.play(tone)
        self.match_card(tone, winner, m.state["rounds"],
                        [("new match", lambda: self.start("duel", m.level)), ("menu", self.quit_match)],
                        gold=gold, lines=[reason] if reason else self.duel_match_lines())

    # ---------------------------------------------------------- online

    def update_duel_online(self):
        """Every frame of an online duel: show each turn the server has settled, then follow it."""
        m = self.match
        v = m.view
        if m.phase == "over":
            if v and v.get("next_match"):
                self.watch = v["next_match"]
                m.id, m.version, m.view, m.finished, m.note = v["next_match"], -1, None, False, ""
                m.phase, m.end, m.board = "live", None, None
                self.poll_at = 0.0
            return
        if not v:
            return
        if m.board is None:
            self.begin_duel(v["state"])
            return
        if m.phase == "cracked":
            if v["status"] == "over":
                self.finish_online()
            elif self.round_card_done():
                m.end, m.phase, m.crossed, m.armed = None, "live", set(), None
                self.duel_follow()
                self.sounds.play("clunk")
            return
        if m.phase == "anim":
            if self.now >= m.wait_until:
                if m.board["phase"] != "done":
                    m.phase = "live"
                elif v["status"] == "over":
                    self.finish_online()
                else:
                    self.duel_round_card(self.press_next)
            return
        st, old = v["state"], m.board
        rev = st.get("reveal")
        if rev and rev["round"] == old["round"] and old["phase"] != "done":
            self.duel_follow()
            self.duel_reveal(True)
        elif v["status"] == "over":
            self.finish_online()
        else:
            calls = {k: c for k, c in st["liar"].items() if k not in old["liar"]} if st["round"] == old["round"] else {}
            shown = st["round"] == old["round"] and st["turn"] > old["turn"] > 0
            self.duel_follow()
            if str(m.you) in calls:
                self.duel_called(calls[str(m.you)]["right"])
            elif calls and list(calls.values())[0]["right"]:
                them = m.seat_names[duel.other(m.you)]
                m.flash, m.flash_color, m.flash_until = f"{them} called your bluff!", RED, self.now + 2.5
            if shown:
                self.duel_reveal(False)

    def duel_follow(self):
        m = self.match
        m.state = m.board = m.view["state"]
        m.own = m.view["mine"]
        m.phase = "play" if self.duel_can_act() else "live"

    # ---------------------------------------------------------- input

    def duel_press(self, label):
        """A keypad key: a code to hide, a guess, or the code to move your lock to."""
        m = self.match
        if m.pick == "liar":
            m.pick = None
        if label == "ok":
            self.duel_ok()
        elif label == "del":
            m.ask, m.entry = None, m.entry[:-1]
        elif label == "0" and not m.entry:
            m.note = "codes never start with 0"
        elif label in m.entry:
            m.note = "each digit once"
        elif len(m.entry) < 4:
            m.ask, m.entry = None, m.entry + label

    def duel_ok(self):
        m = self.match
        if m.ask is None and len(m.entry) < 4:
            m.note = "four digits, or tap a question" if m.board["phase"] == "play" and not m.pick else "four digits"
            self.sounds.play("draw")
        elif m.board["phase"] == "hide":
            if self.duel_send({"hide": m.entry}):
                m.entry = ""
        elif m.pick == "move":
            if m.entry in m.fits:
                m.armed, m.pick, m.entry = m.entry, None, ""
            else:
                m.note = "that does not fit what they know"
                self.sounds.play("draw")
        else:
            move = {"ask": m.ask} if m.ask else {"guess": m.entry}
            if m.armed == "fake":
                move["trick"] = "fake"
            elif m.armed:
                move.update(trick="move", code=m.armed)
            if self.duel_send(move):
                m.entry, m.ask = "", None

    def duel_click(self, pos):
        m = self.match
        if math.dist(pos, HELP_SPOT) < 24 and m.phase not in ("cracked", "over"):
            self.duel_help()
            return
        for digit in range(10):                     # crossing out works while you wait, too
            if strip_rect(digit).collidepoint(pos) and m.board["phase"] == "play":
                m.crossed ^= {str(digit)}
                self.sounds.play("tick")
                return
        if m.phase != "play":
            return
        if m.pick == "liar":
            m.pick = None
            for i, t in enumerate(m.board["tries"][str(m.you)]):
                if t["k"] == "guess" and row_rect("mine", i).collidepoint(pos):
                    self.duel_send({"liar": i})
                    return
        elif TRICK_RECT.collidepoint(pos):
            self.duel_trick()
        elif LIAR_RECT.collidepoint(pos) and m.board["phase"] == "play":
            self.duel_liar()
        elif key_at(pos):
            self.press(key_at(pos))
        elif m.board["phase"] == "play" and not m.pick:
            for rect, card in zip(CARD_RECTS, m.board["cards"]):
                if rect.collidepoint(pos):
                    if m.board["asks"][str(m.you)] >= duel.ASKS:
                        m.note = "no questions left"
                    else:
                        m.ask, m.entry, m.note = None if m.ask == card else card, "", ""
                        self.sounds.play("tick")

    def duel_trick(self):
        """The left button: a code picked for you, or the trick menu."""
        m = self.match
        if m.board["phase"] == "hide":
            m.entry = self.rng.choice(duel.CODES)
        elif m.pick == "move":
            m.entry = self.rng.choice(m.fits)
        elif m.own["trick"]:
            m.note = "one trick a round"
        else:
            told = duelbot.their_clues(m.board, m.own, m.you)
            m.fits = [c for c in duel.fitting(told) if c != m.own["code"]]

            def choose(armed=None, pick=None):
                m.armed, m.pick, m.entry, m.ask, m.note = armed, pick, "", None, ""
            m.pick, self.focus = "trick", 0
            m.menu = [Button("fake their next hint", (300, 320), lambda: choose("fake"), size=(400, 54)),
                      Button("move my lock" if m.fits else "move my lock: no code fits", (300, 388),
                             lambda: choose(pick="move") if m.fits else choose(), size=(400, 54)),
                      Button("no trick", (300, 456), choose, size=(400, 54))]

    def duel_liar(self):
        m = self.match
        if m.pick == "move":
            m.pick, m.entry = None, ""
        elif str(m.you) in m.board["liar"]:
            m.note = "one call a round"
        elif not any(t["k"] == "guess" for t in m.board["tries"][str(m.you)]):
            m.note = "no hints yet"
        else:
            m.pick, m.note = "liar", ""

    def duel_help(self):
        m = self.match

        def close():
            m.pick = None
            self.data["options"]["seen_duel"] = True
            store.save(self.data)
        m.pick, self.focus = "help", 0
        m.menu = [Button("got it", (300, 610), close, size=(220, 50))]

    def duel_menu(self):
        """The buttons of the trick menu or the how-to card, while one is open."""
        m = self.match
        return m.menu if m.duel and m.pick in ("trick", "help") and m.phase not in ("cracked", "over") else []

    # ---------------------------------------------------------- drawing

    def draw_duel(self):
        m = self.match
        b = m.board
        if b is None:
            return
        self.draw_duel_header()
        me, them = str(m.you), str(duel.other(m.you))
        if b["phase"] == "hide":
            self.blit_text("hide a code of your own", 26, (300, 262), INK, "title")
            self.blit_text("four different digits, not starting with 0", 20, (300, 296), PENCIL)
        else:
            self.blit_text("your tries", 18, (154, 180), PENCIL)
            self.blit_text("on your safe", 18, (446, 180), PENCIL)
            pg.draw.line(self.canvas, look.mix(STEEL, PAPER, 0.2), (300, 178), (300, 372), 2)
            for i, t in enumerate(b["tries"][me]):
                told = m.own["answers"].get(str(i))
                self.draw_try("mine", i, t, told)
            for i, t in enumerate(b["tries"][them]):
                self.draw_try("theirs", i, t, duel.ask(t["q"], m.own["code"]) if t["k"] == "ask" else None)
        if m.end and m.end.visible:
            return
        if m.phase != "over":
            self.draw_duel_desk()
            self.draw_status_line()

    def draw_duel_header(self):
        m = self.match
        b, v = m.board, m.view if m.mode == "online" else None
        chips = []
        for seat in (m.you, duel.other(m.you)):
            k = str(seat)
            out = bool(v) and next(p for p in v["players"] if p["seat"] == seat)["out"]
            sub = ("out" if out else "" if m.phase in ("anim", "cracked", "over") else "locked in" if seat in b["locked"]
                   else "no moves left" if b["phase"] == "play" and not b["left"][k]
                   else "hiding a code..." if b["phase"] == "hide" else "thinking...")
            chips.append((seat, m.seat_names[seat], m.state["wins"][k], sub, bool(out)))
        self.draw_chips(chips, None)
        self.canvas.blit(self.pause_icon, (276, 26))
        self.blit_text(f"round {b['round']}", 22, (70, 50), PENCIL)
        left = self.duel_seconds()
        if left is not None and m.phase in ("play", "live") and b["phase"] in ("hide", "play"):
            self.blit_text(f"0:{left:02d}", 28, (530, 50), RED if left <= 7 and m.phase == "play" else PENCIL)
        if self.poll_fails >= 3 and v:
            self.blit_text("reconnecting...", 20, (90, 80), RED)

    def duel_seconds(self):
        """Seconds left to show; the server allows 2 more than it says."""
        m = self.match
        left = m.clock_left if m.mode != "online" else m.deadline - self.now if m.deadline is not None else None
        most = duel.HIDE_TIME if m.board["phase"] == "hide" else duel.TURN_TIME
        return None if left is None else min(most, max(0, math.ceil(left)))

    def draw_try(self, side, i, t, told):
        """One move: a guess with its gold and silver, or a question with its answer."""
        c, m, r = self.canvas, self.match, row_rect(side, i)
        fresh = m.phase == "anim" and t is m.board["tries"][str(m.you if side == "mine" else duel.other(m.you))][-1]
        if fresh or m.pick == "liar" and side == "mine" and t["k"] == "guess":
            pg.draw.rect(c, look.mix(BRASS, PAPER, 0.7), r, border_radius=6)
        self.blit_text(str(t["t"]), 15, (r.left + 10, r.centery), PENCIL)
        if t["k"] == "miss":
            self.blit_text("too slow", 18, r.center, RED)
        elif t["k"] == "ask":
            words = f"{duel.CARDS[t['q']]}: {self.duel_answer(t['q'], told)}"
            surf = look.text(words, 17, INK)
            size = 17
            while surf.get_width() > r.w - 26:
                size -= 1
                surf = look.text(words, size, INK)
            c.blit(surf, surf.get_rect(midleft=(r.left + 22, r.centery)))
        else:
            self.draw_tumblers((r.left + 24, r.top + 1), t["g"], 27, 23, 20, side == "mine")
            pegs = [GOLD] * t["h"][0] + [SILVER] * t["h"][1]
            for k in range(4):
                centre = (r.left + 152 + k * 18, r.centery)
                if k < len(pegs):
                    pg.draw.circle(c, pegs[k], centre, 7)
                else:
                    pg.draw.circle(c, look.mix(STEEL, PAPER, 0.3), centre, 6, 2)
            if t.get("was"):
                self.blit_text("bluff!", 16, (r.left + 250, r.centery), RED)

    def draw_tumblers(self, at, code, pitch, high, size, dim=False):
        """Four brass-edged wheels; digits you crossed out are faint."""
        for k in range(4):
            r = pg.Rect(at[0] + k * pitch, at[1], pitch - 3, high)
            pg.draw.rect(self.canvas, STEEL, r, border_radius=5)
            pg.draw.rect(self.canvas, BRASS_DARK, r, 1, border_radius=5)
            if code and k < len(code):
                faint = dim and code[k] in self.match.crossed
                self.blit_text(code[k], size, r.center, look.mix(PENCIL, STEEL, 0.4) if faint else INK, "title")

    def draw_plate(self, rect, words, on, lit=False, size=18):
        """A small button of the desk; `on` when it can be pressed, `lit` when it is chosen."""
        c = self.canvas
        pg.draw.rect(c, STEEL if on else look.mix(STEEL, PAPER, 0.6), rect, border_radius=8)
        pg.draw.rect(c, ACCENT if lit else BRASS if on else BRASS_DARK, rect, 2, border_radius=8)
        color = ACCENT if lit else INK if on else PENCIL
        rows = look.wrap(words, size, rect.w - 14)
        for k, line in enumerate(rows):
            self.blit_text(line, size, (rect.centerx, rect.centery + (k - (len(rows) - 1) / 2) * (size + 1)), color)

    def draw_duel_desk(self):
        """Everything you play with: questions, crossed-out digits, the code being typed, keys, tricks."""
        c, m, b = self.canvas, self.match, self.match.board
        me, mine = str(m.you), m.phase == "play"
        playing = b["phase"] == "play"
        asks = duel.ASKS - b["asks"][me] if b["phase"] != "done" else 0
        if b["phase"] != "done":
            self.blit_text(f"or ask: {asks} question{'' if asks == 1 else 's'} left", 17, (300, 385), PENCIL)
            for rect, card in zip(CARD_RECTS, b["cards"]):
                self.draw_plate(rect, duel.CARDS[card], mine and playing and asks > 0 and not m.pick, m.ask == card)
        for digit in range(10):
            r, out = strip_rect(digit), str(digit) in m.crossed
            pg.draw.rect(c, look.mix(STEEL, PAPER, 0.7 if out else 0.2), r, border_radius=6)
            self.blit_text(str(digit), 20, r.center, look.mix(PENCIL, PAPER, 0.4) if out else INK)
            if out:
                pg.draw.line(c, RED, (r.left + 6, r.bottom - 6), (r.right - 6, r.top + 6), 2)
        if m.ask:
            self.blit_text("ask, then OK", 22, (300, 512), ACCENT, "title")
        else:
            locked = (m.own.get("move") or {}).get("guess") or ""
            self.draw_tumblers((217, 494), m.entry or locked, 42, 36, 28)
        if b["phase"] == "hide":
            self.draw_plate(TRICK_RECT, "pick one for me", mine)
        elif m.pick == "move":
            self.draw_plate(TRICK_RECT, "pick one for me", mine)
            self.draw_plate(LIAR_RECT, "cancel", mine)
        elif playing:
            used = m.own.get("trick")
            words = ("trick used" if used else "fake: ready" if m.armed == "fake"
                     else f"lock to {m.armed}" if m.armed else "trick")
            self.draw_plate(TRICK_RECT, words, mine and not used, bool(m.armed))
            called = me in b["liar"]
            self.draw_plate(LIAR_RECT, "liar: called" if called else "call liar!", mine and not called, m.pick == "liar")
        self.draw_keypad()
        if m.own.get("code"):
            self.blit_text("your code", 17, (60, 586), PENCIL)
            self.blit_text(m.own["code"], 30, (60, 612), m.colour(m.you), "title")
        if playing:
            left = b["left"][me]
            self.blit_text("moves left", 17, (540, 586), PENCIL)
            self.blit_text(str(left), 30, (540, 612), RED if left <= 2 else GREEN, "title")
        pg.draw.circle(c, PENCIL, HELP_SPOT, 18, 2)
        self.blit_text("?", 24, HELP_SPOT, PENCIL, "title")
        if m.pick in ("trick", "help"):
            self.draw_duel_panel()

    def draw_duel_panel(self):
        m = self.match
        self.canvas.blit(self.dim, (0, 0))
        if m.pick == "trick":
            self.blit_text("one trick a round", 34, (300, 230), INK, "title")
            self.blit_text("it goes with your move, and they won't be told", 20, (300, 266), PENCIL)
            return
        self.blit_text("Safecracker Duel", 40, (300, 150), INK, "title")
        y = 210
        for para in HELP:
            for line in look.wrap(para, 21, 500):
                self.blit_text(line, 21, (300, y))
                y += 27
            y += 14

    def draw_status_line(self):
        """The line under the keypad: what just happened, or what to do."""
        m, b = self.match, self.match.board
        y = 776
        them = m.seat_names[duel.other(m.you)]
        if m.pick in ("trick", "help"):
            return
        if m.note:
            self.blit_text(m.note, 22, (300, y), RED)
        elif m.pick == "liar":
            self.blit_text("tap the hint you don't believe", 22, (300, y), ACCENT)
        elif m.pick == "move":
            self.blit_text("your new code: it must fit all they were told", 22, (300, y), ACCENT)
        elif self.now < m.flash_until and m.flash:
            self.blit_text(m.flash, 24, (300, y), m.flash_color, "title")
        elif m.phase == "play":
            self.blit_text("type your code, then OK" if b["phase"] == "hide" else "guess their code, or ask", 22,
                           (300, y), m.colour(m.you))
        elif m.phase == "live" and b["phase"] in ("hide", "play"):
            self.blit_text(f"waiting for {them}" + "." * (int(self.t * 3) % 4), 22, (300, y), PENCIL)
