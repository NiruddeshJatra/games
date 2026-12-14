"""Sound effects, made in code when the game starts (no audio files to license)."""
import math
import random
from array import array

import pygame as pg


class Sounds:
    def __init__(self, enabled=True):
        self.enabled = enabled
        try:
            if not pg.mixer.get_init():
                pg.mixer.init()
            self.bank = _make_all(*pg.mixer.get_init())
        except Exception:       # no sound card, or the browser said no: play silently
            self.bank = {}

    def play(self, name):
        if self.enabled and self.bank.get(name):
            random.choice(self.bank[name]).play()


def _make_all(rate, size, channels):
    rng = random.Random(5)

    def sound(values):
        return _to_sound(values, size, channels)

    return {
        "paper": [sound(_scratch(rate, 0.15, rng, brightness=0.5, grit=g)) for g in (31, 38, 45)],
        "erase": [sound(_scratch(rate, 0.5, rng, vol=0.45, brightness=0.12, grit=9))],
        "eat": [sound(_tones(rate, [(0, 880, 0.05, 60), (0.05, 1320, 0.06, 50)], 0.12, vol=0.25))],
        "tick": [sound(_tones(rate, [(0, f, 0.03, 140)], 0.035, vol=0.18)) for f in (1700, 1900, 2100)],
        "clunk": [sound(_tones(rate, [(0, 98, 0.3, 12), (0, 196, 0.18, 22), (0.02, 1200, 0.04, 90)], 0.32, vol=0.55))],
        "tap": [sound(_tones(rate, [(0, 660, 0.08, 45)], 0.08, vol=0.22))],
        "win": [sound(_tones(rate, [(0, 523, 0.5, 6), (0.09, 659, 0.5, 6),
                                    (0.18, 784, 0.5, 6), (0.27, 1046, 0.6, 5)], 0.9))],
        "lose": [sound(_tones(rate, [(0, 392, 0.4, 5), (0.16, 330, 0.4, 5), (0.32, 262, 0.6, 4)], 1.0))],
        "draw": [sound(_tones(rate, [(0, 440, 0.25, 9), (0.14, 440, 0.35, 7)], 0.55))],
    }


def _tones(rate, notes, length, vol=0.3):
    """notes: (start seconds, frequency, duration, how fast it fades)."""
    out = [0.0] * int(rate * length)
    for start, freq, dur, fade in notes:
        first, step = int(start * rate), math.tau * freq / rate
        for k in range(min(int(dur * rate), len(out) - first)):
            t = k / rate
            env = min(1.0, t / 0.004) * math.exp(-fade * t)
            out[first + k] += vol * env * (math.sin(step * k) + 0.3 * math.sin(2 * step * k))
    return out


def _scratch(rate, length, rng, vol=0.5, brightness=0.35, grit=38):
    """Filtered noise that stutters, like paper dragged across slate."""
    n, y, phase, out = int(rate * length), 0.0, rng.uniform(0, math.tau), []
    for k in range(n):
        t = k / n
        env = min(1.0, t * 12) * (1 - t) ** 1.5
        stutter = 0.55 + 0.45 * abs(math.sin(phase + math.tau * grit * k / rate))
        y += brightness * (rng.uniform(-1, 1) - y)
        out.append(vol * env * stutter * y * 1.8)
    return out


def _to_sound(values, size, channels):
    values = [max(-1.0, min(1.0, v)) for v in values]
    if abs(size) == 16:
        data = array("h", [int(v * 30000) for v in values])
    elif size == 32:
        data = array("f", values)
    elif size == -8:
        data = array("b", [int(v * 120) for v in values])
    else:
        data = array("B", [int(128 + v * 120) for v in values])
    if channels > 1:
        data = array(data.typecode, [v for v in data for _ in range(channels)])
    return pg.mixer.Sound(buffer=data.tobytes())
