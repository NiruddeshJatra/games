import pytest

from safe.ui import DIAL, KEYS, RADIUS, key_at, key_rect, number_at


@pytest.mark.parametrize("k", range(12))
def test_every_key_is_found_where_it_is_drawn(k):
    assert key_at(key_rect(k).center) == KEYS[k]


def test_gaps_between_keys_hit_nothing():
    assert key_at((240, 566)) is None


def test_the_dial_ring_points_at_numbers():
    x, y = DIAL
    r = RADIUS - 15
    assert number_at((x, y - r)) == 100            # top
    assert number_at((x + r, y)) == 25             # right
    assert number_at((x, y + r)) == 50
    assert number_at((x - r, y)) == 75
    assert number_at(DIAL) is None                  # the middle is not the ring
