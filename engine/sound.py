"""Sound for every game: effects, music beds and volumes, on three buses.

master scales everything; sfx scales effects; music scales the looping beds.
Effects are short sounds picked from a bank (a name can have a few variants,
chalk_1.ogg, chalk_2.ogg, played at random so repeats don't sound mechanical).
Music beds loop on channels kept aside for them and crossfade when the game
changes mood; duck() dips them under a sting such as a win.

Without a sound device (or before the browser allows sound) it stays silent.
"""
import random
import re
from pathlib import Path

import pygame as pg

from engine.store import VOLUMES as DEFAULTS
POLYPHONY = 3          # the same effect at most this many times at once
BED_CHANNELS = 3       # channels kept for music, so beds can crossfade
FADE = 1.0             # seconds for a bed to fade fully in or out
DUCK = 0.35            # music level while ducked
DUCK_IN, DUCK_OUT = 0.08, 0.6   # seconds to dip, seconds to come back
VARIANCE = 0.15        # effects play up to this much quieter, at random
UI = Path(__file__).parent / "sounds" / "ui"
UI_GAIN = {"hover": 0.3, "click": 0.55, "back": 0.5, "toggle": 0.5, "confirm": 0.5}   # menus stay in the background
KINDS = (".ogg", ".wav", ".mp3")


def load_bank(folder):
    """{name: [Sound, ...]} from a folder; chalk_1.ogg and chalk_2.ogg are both 'chalk'."""
    folder = Path(folder) if folder else None
    if not folder or not folder.is_dir():
        return {}
    bank = {}
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() not in KINDS:
            continue
        try:
            snd = pg.mixer.Sound(str(path))
        except Exception:
            continue
        bank.setdefault(re.sub(r"_\d+$", "", path.stem), []).append(snd)
    return bank


class Mixer:
    def __init__(self, bank, beds=None, volumes=None, rng=None, enabled=True):
        self.bank, self.beds = bank, beds or {}
        self.volumes = volumes if volumes is not None else {}
        for bus, level in DEFAULTS.items():
            self.volumes.setdefault(bus, level)
        self.rng = rng or random.Random()
        self.enabled, self.music_on = enabled, True
        self._playing = {}            # effect name: [Channel, ...], oldest first
        self._bed, self._level, self._channel = None, {}, {}
        self._duck, self._duck_hold = 1.0, 0.0
        if self.beds and pg.mixer.get_init():
            pg.mixer.set_reserved(BED_CHANNELS)

    @classmethod
    def create(cls, folder, volumes=None, enabled=True):
        """The game's sounds from folder (beds in folder/music) plus the shared menu sounds."""
        try:
            if not pg.mixer.get_init():
                pg.mixer.init()
        except Exception:
            return cls({}, volumes=volumes, enabled=enabled)
        bank = {**load_bank(UI), **load_bank(folder)}
        beds = {name: snds[0] for name, snds in load_bank(Path(folder) / "music" if folder else None).items()}
        return cls(bank, beds=beds, volumes=volumes, enabled=enabled)

    # effects ---------------------------------------------------------------
    def play(self, name, volume=1.0):
        variants = self.bank.get(name)
        if not self.enabled or not variants:
            return None
        live = [c for c in self._playing.get(name, []) if c.get_busy() and c.get_sound() in variants]
        while len(live) >= POLYPHONY:
            live.pop(0).stop()
        channel = self.rng.choice(variants).play()
        if channel is None:
            return None
        v = self.volumes
        gain = volume * UI_GAIN.get(name, 1.0) * (1 - self.rng.uniform(0, VARIANCE))
        channel.set_volume(v["master"] * v["sfx"] * gain)
        self._playing[name] = live + [channel]
        return channel

    # volumes ---------------------------------------------------------------
    def set_volume(self, bus, level):
        self.volumes[bus] = max(0.0, min(1.0, float(level)))
        self._apply()

    # music -----------------------------------------------------------------
    def music(self, name):
        """Fade to bed `name` (None: fade to silence)."""
        self._bed = name if name in self.beds else None
        if self._bed and self._bed not in self._channel:
            channel = self._free_bed_channel()
            if channel is None:
                return
            channel.play(self.beds[self._bed], loops=-1)
            channel.set_volume(0)
            self._channel[self._bed], self._level[self._bed] = channel, 0.0

    def duck(self, seconds):
        """Dip the music for a few seconds, under a sting."""
        self._duck_hold = max(self._duck_hold, seconds)

    def update(self, dt):
        """Call once a frame with the seconds since the last one."""
        for name in list(self._level):
            goal = 1.0 if name == self._bed else 0.0
            step = dt / FADE
            level = self._level[name]
            level = min(goal, level + step) if level < goal else max(goal, level - step)
            self._level[name] = level
            if level == 0 and goal == 0:
                self._channel.pop(name).stop()
                del self._level[name]
        if self._duck_hold > 0:
            self._duck_hold = max(0.0, self._duck_hold - dt)
            self._duck = max(DUCK, self._duck - dt * (1 - DUCK) / DUCK_IN)
        else:
            self._duck = min(1.0, self._duck + dt * (1 - DUCK) / DUCK_OUT)
        self._apply()

    def bed_volume(self, name):
        channel = self._channel.get(name)
        return channel.get_volume() if channel else 0.0

    def _apply(self):
        v = self.volumes
        base = v["master"] * v["music"] * self._duck * (1 if self.enabled and self.music_on else 0)
        for name, channel in self._channel.items():
            channel.set_volume(base * self._level[name])

    def _free_bed_channel(self):
        for k in range(BED_CHANNELS):          # a bed fading out is still busy
            channel = pg.mixer.Channel(k)
            if not channel.get_busy():
                return channel
        return None
