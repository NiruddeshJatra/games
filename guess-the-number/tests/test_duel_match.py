"""A duel against a computer character, played through the app."""
import random

import pygame as pg
import pytest

from safe import duel, store
from safe.duelscreen import CARD_RECTS, HELP_SPOT, LIAR_RECT, TRICK_RECT, row_rect, strip_rect
from safe.game import App


@pytest.fixture
def app(monkeypatch, tmp_path):
    pg.init()
    monkeypatch.setattr(store, "default_path", lambda: str(tmp_path / "guess.json"))
    a = App()
    a.rng = random.Random(3)
    a.data["options"]["seen_duel"] = True
    a.start("duel", "logical")
    a.match.bot_at = 1e9                                       # the computer waits until a test lets it move
    yield a


def type_code(app, code):
    for ch in code:
        app.press(ch)
    app.press("ok")


def begin(app, code="7305", theirs="4812"):
    type_code(app, code)
    m = app.match
    m.full["secret"]["codes"]["2"] = theirs
    m.full["cards"] = ["sum", "high", "parity"]
    app.duel_sync()
    m.bot_at = 1e9
    return m


def reply(app, move):
    """The computer's move, chosen by the test; then the turn is shown."""
    duel.lock_in(app.match.full, 2, move)
    app.update(0.01)
    for _ in range(40):
        app.update(0.05)
    app.match.bot_at = 1e9


def test_you_hide_a_code_first(app):
    m = app.match
    assert m.board["phase"] == "hide" and 2 in m.board["locked"]
    type_code(app, "77")
    assert m.entry == "7" and m.note                           # each digit once, and four of them
    app.press("3"), app.press("0"), app.press("5"), app.press("ok")
    assert m.own["code"] == "7305" and m.board["phase"] == "play" and m.board["turn"] == 1


def test_a_code_never_starts_with_zero(app):
    app.press("0")
    assert app.match.entry == "" and app.match.note


def test_pick_one_for_me(app):
    app.click(TRICK_RECT.center)
    app.press("ok")
    assert app.match.own["code"] in duel.CODES


def test_a_guess_is_shown_once_both_are_in(app):
    m = begin(app)
    type_code(app, "4821")
    assert m.board["tries"]["1"] == [] and m.phase != "play"
    app.draw()
    reply(app, {"ask": "sum"})
    assert m.board["tries"]["1"][0]["h"] == [2, 2] and m.phase == "play"
    assert m.board["tries"]["2"][0]["k"] == "ask"
    app.draw()


def test_asking_takes_a_tap_and_ok(app):
    m = begin(app)
    app.click(CARD_RECTS[0].center)
    assert m.ask == "sum" and not m.board["locked"]
    app.press("5")
    assert m.ask is None and m.entry == "5"
    app.click(CARD_RECTS[0].center)
    app.press("ok")
    reply(app, {"guess": "1234"})
    assert m.own["answers"] == {"0": "15"} and m.board["asks"]["1"] == 1


def test_crossing_out_a_digit_is_only_a_note(app):
    m = begin(app)
    app.click(strip_rect(7).center)
    assert m.crossed == {"7"}
    app.click(strip_rect(7).center)
    assert m.crossed == set()


def test_faking_a_hint(app):
    m = begin(app)
    app.click(TRICK_RECT.center)
    app.active_buttons()[0].action()
    assert m.armed == "fake" and m.pick is None
    type_code(app, "5678")
    reply(app, {"guess": "7346"})
    assert m.own["trick"]["k"] == "fake" and m.armed is None
    app.click(TRICK_RECT.center)
    assert m.pick is None and m.note                           # one trick a round


def test_moving_the_lock(app):
    m = begin(app)
    type_code(app, "5678")
    reply(app, {"guess": "7189"})
    app.click(TRICK_RECT.center)
    app.active_buttons()[1].action()
    type_code(app, "9305")
    assert m.armed is None and m.note                          # does not fit what they were told
    m.entry = ""
    type_code(app, "7346")
    assert m.armed == "7346" and m.pick is None
    type_code(app, "5679")
    reply(app, {"guess": "7305"})
    assert m.own["code"] == "7346"


def test_calling_liar(app):
    m = begin(app)
    type_code(app, "5678")
    reply(app, {"guess": "7189"})
    app.click(LIAR_RECT.center)
    assert m.pick == "liar"
    app.click(row_rect("mine", 0).center)
    assert m.pick is None and m.board["left"]["1"] == duel.MOVES - 2      # that hint was true: a move is gone
    app.click(LIAR_RECT.center)
    assert m.pick is None


def test_catching_a_bluff(app):
    m = begin(app)
    type_code(app, "5678")
    reply(app, {"guess": "7189", "trick": "fake"})            # it covers a guess made on the same turn
    assert m.board["tries"]["1"][0]["h"] != duel.hint("4812", "5678")
    app.click(LIAR_RECT.center)
    app.click(row_rect("mine", 0).center)
    assert m.board["tries"]["1"][0]["h"] == duel.hint("4812", "5678") and m.board["left"]["1"] == duel.MOVES - 1
    app.draw()


def test_running_out_of_time_loses_the_move_then_the_match(app):
    m = begin(app)
    for k in range(3):
        duel.lock_in(m.full, 2, {"guess": "1234"})
        for _ in range(int(duel.TURN_TIME / 0.05) + 40):
            app.update(0.05)
    assert m.phase == "over" and "time" in m.end.lines[0]
    assert app.data["record"]["logical"]["loss"] == 1


def test_a_round_ends_on_the_card_and_a_match_on_the_match_card(app):
    m = begin(app)
    type_code(app, "4812")
    reply(app, {"guess": "1234"})
    assert m.phase == "cracked" and m.end.tone == "win" and m.end.score == [1, 0]
    app.update(2.1), app.draw()
    m.end.buttons[0].action()
    assert m.phase == "play" and m.board["round"] == 2 and m.board["phase"] == "hide" and m.end is None
    m = begin(app)
    type_code(app, "4812")
    reply(app, {"guess": "1234"})
    assert m.phase == "over" and app.data["record"]["logical"]["win"] == 1
    app.update(2.1), app.draw()


def test_the_how_to_card_shows_once_and_stops_the_clock(app):
    app.data["options"].pop("seen_duel")
    app.start("duel", "forgetful")
    m = app.match
    left = m.clock_left
    app.update(1.0)
    assert m.pick == "help" and m.clock_left == left
    app.draw()
    app.active_buttons()[0].action()
    assert m.pick is None and app.data["options"]["seen_duel"]
    app.click(HELP_SPOT)
    assert m.pick == "help"


@pytest.mark.parametrize("who", ["forgetful", "logical", "trickster"])
def test_every_character_plays_a_whole_match(app, who):
    app.start("duel", who)
    m, rng = app.match, random.Random(7)
    for _ in range(6000):
        app.update(0.1)
        if m.phase == "over":
            break
        if m.end and m.end.ready:
            m.end.buttons[0].action()
        elif m.phase == "play":
            type_code(app, rng.choice(duel.CODES))
    assert m.phase == "over" and sum(app.data["record"][who].values()) == 1


def test_the_menu_offers_the_characters_and_the_classic_game(app):
    app.go("levels")
    assert [b.label for b in app.buttons] == ["Forgetful", "Logical", "Trickster", "classic: 1 to 100", "back"]
    app.buttons[3].action()
    assert [b.label for b in app.buttons] == ["Easy", "Medium", "Hard", "back"]
    app.draw()
