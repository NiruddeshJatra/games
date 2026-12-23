"""The card shown when a round ends: its timing, its words and the records behind the gold line."""
from engine import roundcard as rc


def card(**kw):
    kw.setdefault("stats", [("moves", "7"), ("time", "42 s")])
    return rc.RoundCard("you win!", "win", **kw)


def run(c, seconds):
    for _ in range(round(seconds * 100)):
        c.update(0.01)


def test_the_board_shows_for_a_second_then_the_card_slides_over_it():
    c = card(score=[2, 1])
    run(c, 0.95)
    assert not c.visible and c.offset > 0
    run(c, 0.1)
    assert c.visible and c.offset > 0
    run(c, rc.SLIDE)
    assert c.offset == 0


def test_buttons_wake_one_second_after_the_card_is_up():
    c = card(score=[2, 1])
    run(c, rc.SHOW_AFTER + 0.9)
    assert not c.ready
    run(c, 0.2)
    assert c.ready


def test_the_new_point_lands_when_the_count_up_ends():
    c = card(score=[2, 1], gained=0)
    run(c, 1.2)
    assert c.score_text() == "1 - 1"
    run(c, rc.COUNT)
    assert c.score_text() == "2 - 1"


def test_xp_counts_up_fast_then_slow():
    c = card(score=[3, 1], xp=100)
    run(c, 1.0)
    assert c.xp_text() == "+0 xp"
    run(c, rc.COUNT / 2)
    assert 80 <= int(c.xp_text()[1:-3]) < 100        # past halfway at half time
    run(c, rc.COUNT)
    assert c.xp_text() == "+100 xp"


def test_layout_keeps_every_line_apart_and_inside_the_card():
    c = card(score=[3, 1], xp=60, gold="fastest win yet: 9 s", pips=["a", "b", "a"], buttons=4,
             stats=[("a", "1"), ("b", "2"), ("c", "3"), ("d", "4")], lines=["rating +12", "you reached Ace!"])
    ys = sorted({y for _, _, _, (_, y), _, _ in c.items()} | {c.pips_y} | {s[0][1] for s in c.slots})
    assert all(b - a >= 20 for a, b in zip(ys, ys[1:]))
    assert c.rect.top <= ys[0] - 15 and ys[-1] + 15 <= c.rect.bottom
    assert 160 <= c.rect.top and c.rect.bottom <= 790


def test_no_gold_line_without_a_record():
    assert not [i for i in card(score=[1, 0]).items() if i[0] == "gold"]
    assert [i for i in card(score=[1, 0], gold="x").items() if i[0] == "gold"]


def test_four_buttons_make_two_rows_and_never_overlap():
    slots = card(buttons=4).slots
    assert len({y for (_, y), _ in slots}) == 2
    assert len({x for (x, _), _ in slots}) == 2
    assert len({y for (_, y), _ in card(buttons=3).slots}) == 1


def test_a_record_is_claimed_only_when_an_old_one_is_beaten():
    options = {}
    assert not rc.beats(options, "fast", 90, low=True) and options["fast"] == 90     # the first is just kept
    assert not rc.beats(options, "fast", 90, low=True)
    assert rc.beats(options, "fast", 80, low=True) and options["fast"] == 80
    assert not rc.beats(options, "long", 5)
    assert rc.beats(options, "long", 6) and options["long"] == 6
    options["long"] = "junk"                                   # a hand-edited save file
    assert not rc.beats(options, "long", 7) and options["long"] == 7


def test_clock_and_streak_words():
    assert rc.clock(9.4) == "9 s" and rc.clock(59.7) == "1:00" and rc.clock(102) == "1:42"
    assert rc.in_a_row(["X", "O", "X", "X"], "X") == 2
    assert rc.in_a_row(["X", "O"], "X") == 0


def view(ready, starts_ms=9000, me=1):
    return {"you": me, "status": "playing", "starts_ms": starts_ms, "state": {"ready": ready}, "players": [
        {"seat": 1, "bot": False, "out": None}, {"seat": 2, "bot": False, "out": None},
        {"seat": 3, "bot": True, "out": None}, {"seat": 4, "bot": False, "out": "resign"}]}


def test_waits_only_for_people_still_in():
    names = {1: "you", 2: "munia", 3: "computer", 4: "gone"}
    assert rc.waiting_words(view([1]), names, 9) == "waiting for munia..."
    assert rc.waiting_words(view([1]), names, 4.2) == "waiting for munia... 5"
    assert rc.waiting_words(view([2]), names, 9) == "munia is ready"
    assert rc.waiting_words(view([]), names, 9) == ""
    assert rc.waiting_words(view([1, 2]), names, 1) == "starting..."


class Host(rc.CardHost):
    def __init__(self):
        self.scene, self.paused = "play", False
        self.match = type("M", (), {"end": None})()


def test_host_offers_buttons_only_while_the_card_is_up_and_guards_them():
    h = Host()
    assert h.card_buttons() == [] and not h.card_blocks()
    h.match.end = c = card(score=[1, 0])
    c.buttons = ["next"]
    assert h.card_buttons() == [] and h.card_blocks()
    run(c, rc.SHOW_AFTER + rc.SLIDE + 0.02)
    assert h.card_buttons() == ["next"] and h.card_blocks()
    run(c, rc.GUARD)
    assert not h.card_blocks()
    h.paused = True
    c2 = h.match.end = card(score=[1, 0])
    assert not h.card_blocks() and c2                       # the pause menu is never held back
