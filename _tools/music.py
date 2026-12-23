"""The music of all four games, written as notes and played by small synths.

python _tools/music.py     -> each game's sounds/music/{menu,play,win,lose}.ogg (22050 Hz mono, seamless loops)
Needs numpy and soundfile, only here: the games just play the files.
"""
from pathlib import Path

import numpy as np
import soundfile as sf

RATE = 22050
rng = np.random.default_rng(7)
SEMI = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def hz(note):                                   # "C4", "Eb3", "F#5"
    n = SEMI[note[0]] + 12 * (int(note[-1]) + 1) + note.count("#") - note[1:].count("b")
    return 440 * 2 ** ((n - 69) / 12)


def t_(sec):
    return np.arange(int(sec * RATE)) / RATE


def ends(x, attack=.004, release=.03):
    a, r = int(attack * RATE), int(release * RATE)
    x[:a] *= np.linspace(0, 1, a)
    x[-r:] *= np.linspace(1, 0, r)
    return x


def additive(f, sec, parts, decay):             # parts: (multiple, level, how much faster it fades)
    t = t_(sec)
    return ends(sum(l * np.sin(2 * np.pi * f * m * t) * np.exp(-t * decay * d)
                    for m, l, d in parts if f * m < 9000))


def piano(f, sec):
    return additive(f, sec + 1.4, [(1, 1, 1), (2.001, .42, 1.5), (3.003, .18, 2.2), (4.01, .08, 3), (5.02, .04, 4)], 1.9)


def kalimba(f, sec):
    return additive(f, sec + .9, [(1, 1, 1), (2, .16, 1.6), (5.4, .13, 6), (8.9, .05, 9)], 3.4)


def celesta(f, sec):
    return additive(f, sec + 1.6, [(1, 1, 1), (4, .22, 2.6), (6.8, .05, 5)], 2.3)


def brass(f, sec):                              # slow swell, brighter as it opens
    t = t_(sec + .35)
    env = np.minimum(t / .28, 1) * np.minimum((t[-1] - t) / .35, 1)
    wob = 2 * np.pi * f * t + .05 * np.sin(2 * np.pi * 4.6 * t)
    return sum(env ** (1 + .45 * k) * np.sin(k * wob) / k ** 1.35 for k in range(1, 8) if k * f < 5000) * .6


def bass(f, sec):
    return additive(f, sec + .25, [(1, 1, 1), (2, .3, 1.8), (3, .1, 3)], 1.6)


def bleep(f, sec):                              # a soft square, like an LCD game's one voice
    t = t_(max(.06, sec * .8))
    x = sum(np.sin(2 * np.pi * f * k * t) / k for k in (1, 3, 5, 7) if f * k < 9000)
    return ends(x * (.45 + .55 * np.exp(-t * 9)), .002, .012) * .8


def noise(sec, low, high, decay, attack=.001):
    n = int(sec * RATE)
    spec = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / RATE)
    spec *= np.exp(-((np.log2(np.maximum(f, 1)) - np.log2((low * high) ** .5)) / (np.log2(high / low) / 2)) ** 2)
    x = np.fft.irfft(spec, n)
    t = t_(sec)[:n]
    return ends(x / np.abs(x).max() * np.exp(-t * decay) * np.minimum(t / attack, 1), .001, .02)


CHALK = lambda: noise(.07, 1400, 4200, 70)
PENCIL = lambda: noise(.17, 2600, 7000, 13, .05)
TICK = lambda: noise(.04, 2600, 4200, 130) + .5 * additive(1900, .04, [(1, 1, 1)], 120)
TOCK = lambda: noise(.05, 1200, 2200, 110) + .5 * additive(1150, .05, [(1, 1, 1)], 100)
BLIP = lambda: noise(.03, 3000, 8000, 120)


class Loop:
    def __init__(self, bpm, bars, per_bar=4):
        self.beat, self.per_bar = 60 / bpm, per_bar
        self.dry = np.zeros(int(round(bars * per_bar * self.beat * RATE)))

    def put(self, x, beat, vol):                # what rings past the end comes in at the start: no seam
        at = int(round(beat * self.beat * RATE))
        np.add.at(self.dry, (np.arange(len(x)) + at) % len(self.dry), x * vol)

    def tune(self, synth, text, vol, start=0):  # "C5:1 -:.5 E5:1.5": note:beats, - is a rest
        beat = start
        for word in text.split():
            note, beats = word.split(":")
            if note != "-":
                self.put(synth(hz(note), float(beats) * self.beat), beat, vol * rng.uniform(.88, 1))
            beat += float(beats)
        return beat

    def chords(self, synth, chords, pattern, vol, step=.5):   # pattern: which chord note at each step, . rests
        for bar, chord in enumerate(chords):
            notes = chord.split()
            for i, c in enumerate(pattern):
                if c != ".":
                    self.put(synth(hz(notes[int(c)]), step * self.beat), bar * self.per_bar + i * step, vol)

    def pad(self, synth, chords, vol):
        for bar, chord in enumerate(chords):
            for n in chord.split():
                self.put(synth(hz(n), self.per_bar * self.beat), bar * self.per_bar, vol)

    def hits(self, kinds, pattern, vol, step=.5):
        for i in range(int(round(len(self.dry) / RATE / self.beat / step))):
            c = pattern[i % len(pattern)]
            if c != ".":
                self.put(kinds[c](), i * step, vol * rng.uniform(.75, 1))

    def done(self, room, wet):                  # a round reverb, so the tail loops too
        n = len(self.dry)
        t = np.arange(n) / RATE
        ir = rng.standard_normal(n) * np.exp(-t * 6.9 / room)
        spec = np.fft.rfft(ir / np.sqrt((ir ** 2).sum()))
        f = np.fft.rfftfreq(n, 1 / RATE)
        x = self.dry + wet * np.fft.irfft(np.fft.rfft(self.dry) * spec / (1 + (f / 2500) ** 2), n)
        spec = np.fft.rfft(x)
        spec[f < 45] = 0
        x = np.fft.irfft(spec, n)
        x *= .085 / np.sqrt((x ** 2).mean())    # every loop equally loud
        return np.tanh(x * 1.1) / 1.1


def ttt_win():      # chalkboard: an easy piano, chalk taps for a drum
    s = Loop(92, 8)
    c = ["C3 G3 E4 G4", "A2 G3 C4 E4", "F2 F3 A3 C4", "G2 F3 B3 D4", "C3 G3 E4 G4", "E3 G3 B3 E4", "F2 F3 A3 C4", "G2 F3 B3 D4"]
    s.chords(piano, c, "0.21.231", .3)
    s.tune(piano, "E5:1 G5:.5 E5:.5 C5:1 D5:1  E5:1.5 C5:.5 A4:2  A4:.5 C5:.5 D5:.5 E5:.5 F5:1 E5:1  D5:3 -:1 "
                  "E5:1 G5:.5 E5:.5 C6:1 B5:1  G5:1.5 E5:.5 B4:2  A4:.5 C5:.5 F5:1 E5:.5 D5:.5 C5:1  D5:1.5 B4:.5 G4:1 -:1", .5)
    s.hits({"x": CHALK}, "..x...xx", .16)
    return s.done(1.1, .35)


def ttt_lose():
    s = Loop(72, 6)
    c = ["A2 E3 C4 E4", "F2 F3 A3 C4", "C3 G3 E4 G4", "G2 D3 B3 D4", "D3 A3 F4 A4", "E3 G#3 B3 D4"]
    s.chords(piano, c, "0.1.2.1.", .32)
    s.tune(piano, "E5:1.5 D5:.5 C5:2  A4:1.5 B4:.5 C5:2  G4:1 C5:1 E5:1.5 D5:.5  D5:3 -:1  F5:1.5 E5:.5 D5:1 A4:1  B4:2 G#4:1 -:1", .45)
    s.hits({"x": CHALK}, "....x...", .1)
    return s.done(1.5, .5)


def dots_win():     # paper and pencil: a thumb piano skipping along, pencil strokes under it
    s = Loop(108, 10)
    c = ["G2 G3 B3 D4", "E3 G3 B3 E4", "C3 G3 C4 E4", "D3 F#3 A3 D4", "G2 G3 B3 D4",
         "B2 F#3 B3 D4", "C3 G3 C4 E4", "A2 G3 C4 E4", "D3 F#3 A3 C4", "D3 F#3 A3 D4"]
    s.chords(kalimba, c, "0.2.1.32", .4)
    s.tune(kalimba, "D5:.5 B4:.5 D5:.5 G5:1 -:.5 F#5:.5 G5:.5  E5:1 B4:1 G4:1 -:1  C5:.5 E5:.5 G5:.5 E5:1 -:.5 C5:1  D5:1 F#5:1 A5:1 -:1 "
                    "B5:.5 A5:.5 G5:.5 D5:1 -:.5 B4:1  D5:1 F#5:1 B4:1 -:1  E5:.5 G5:.5 E5:.5 C5:1 -:.5 D5:1  E5:1 C5:1 A4:1 -:1 "
                    "F#4:.5 A4:.5 C5:.5 D5:.5 F#5:1 E5:1  D5:2 -:2", .55)
    s.hits({"x": PENCIL}, "x.xxx.x.", .11)
    return s.done(.8, .25)


def dots_lose():
    s = Loop(80, 8)
    c = ["E3 G3 B3 E4", "C3 G3 C4 E4", "G2 D3 B3 D4", "D3 F#3 A3 D4", "E3 G3 B3 E4", "A2 E3 A3 C4", "B2 F#3 A3 D#4", "B2 F#3 B3 D#4"]
    s.chords(kalimba, c, "0..1.2..", .42)
    s.tune(kalimba, "B4:1 E5:1 G5:1.5 F#5:.5  E5:2 -:2  D5:1 B4:1 G4:1.5 A4:.5  A4:2 -:2  B4:1 E5:1 F#5:1 G5:1  A5:1.5 G5:.5 E5:2  F#5:1 D#5:1 B4:2  -:4", .5)
    s.hits({"x": PENCIL}, "x.......", .1)
    return s.done(1.2, .4)


def guess_win():    # brass and clockwork: the safe ticks, a small brass section opens up
    s = Loop(100, 9)
    c = ["Bb2 F3 D4", "Eb3 G3 Bb3", "F3 A3 C4", "Bb2 F3 D4", "G2 G3 Bb3 D4", "Eb3 G3 C4", "F3 A3 Eb4", "Bb2 F3 D4", "Bb2 F3 D4"]
    s.pad(brass, c, .2)
    s.chords(celesta, ["Bb4 D5 F5", "G4 Bb4 Eb5", "A4 C5 F5", "Bb4 D5 F5", "G4 Bb4 D5", "G4 C5 Eb5", "A4 C5 Eb5", "Bb4 D5 F5", "Bb4 D5 F5"],
             "0121.1.2", .17)
    s.tune(brass, "F4:1 Bb4:1 D5:2  Eb5:1.5 D5:.5 Bb4:2  C5:1 F4:1 A4:1 C5:1  D5:3 -:1  D5:1 G4:1 Bb4:2  C5:1.5 D5:.5 Eb5:2  C5:1 A4:1 F4:2  Bb4:3 -:1  -:4", .33)
    s.hits({"i": TICK, "o": TOCK}, "i.o.i.o.", .15)
    return s.done(1.3, .4)


def guess_lose():
    s = Loop(76, 7)
    c = ["G2 D3 Bb3", "Eb3 G3 Bb3", "C3 G3 Eb4", "D3 A3 F#4", "G2 D3 Bb3", "C3 G3 Eb4", "D3 F#3 C4"]
    s.pad(brass, c, .2)
    s.tune(celesta, "D5:1 -:1 Bb4:1 G4:1  G4:1 -:1 Bb4:2  C5:1 -:1 Eb5:1 D5:1  A4:2 -:2  D5:1 -:1 G5:1 F5:1  Eb5:1 -:1 C5:2  A4:1 C5:1 F#4:1 -:1", .42)
    s.hits({"i": TICK, "o": TOCK}, "i...o...", .15)
    return s.done(1.7, .5)


def snake_win():    # LCD: one beeping voice, a blip for a drum
    s = Loop(132, 12)
    b = ["C3", "C3", "F3", "G3", "A2", "A2", "D3", "G3", "C3", "E3", "F3", "G3"]
    s.chords(bleep, b, "0..0..0.", .2)
    s.tune(bleep, "C5:.5 E5:.5 G5:.5 E5:.5 C6:1 G5:1  E5:.5 G5:.5 E5:.5 C5:.5 D5:1 -:1  F5:.5 A5:.5 C6:.5 A5:.5 F5:1 E5:1  D5:.5 E5:.5 D5:.5 B4:.5 G4:1 -:1 "
                  "A4:.5 C5:.5 E5:.5 C5:.5 A5:1 E5:1  C5:.5 E5:.5 C5:.5 A4:.5 B4:1 -:1  D5:.5 F5:.5 A5:.5 F5:.5 D5:1 C5:1  B4:.5 D5:.5 G5:.5 F5:.5 D5:1 -:1 "
                  "E5:.5 G5:.5 C6:.5 G5:.5 E5:1 C5:1  G5:.5 B5:.5 G5:.5 E5:.5 B4:1 -:1  A5:.5 G5:.5 F5:.5 E5:.5 D5:1 F5:1  G5:.5 F5:.5 D5:.5 B4:.5 G4:1 -:1", .3)
    s.hits({"x": BLIP}, "..x...x.", .09)
    return s.done(.4, .12)


def snake_lose():
    s = Loop(96, 8)
    b = ["A2", "F2", "D3", "E3", "A2", "F2", "D3", "E3"]
    s.chords(bleep, b, "0.....0.", .2)
    s.tune(bleep, "E5:1 D5:.5 C5:.5 A4:2  C5:1 A4:.5 G4:.5 F4:2  D4:.5 F4:.5 A4:1 G4:.5 F4:.5 D4:1  E4:2 -:2 "
                  "A4:1 C5:.5 E5:.5 A5:2  G5:1 F5:.5 E5:.5 C5:2  D5:.5 C5:.5 A4:1 F4:1 D4:1  E4:1 G#4:1 E4:1 -:1", .28)
    s.hits({"x": BLIP}, "....x...", .08)
    return s.done(.5, .15)


def soft(f, sec):       # the LCD voice with its edge taken off
    t = t_(max(.08, sec * .9))
    x = sum(np.sin(2*np.pi*f*k*t)/k**2 for k in (1,3,5) if f*k < 9000)
    return ends(x*np.exp(-t*3.2), .004, .03)


def ttt_menu():
    s = Loop(84, 16)
    a = ["C3 G3 E4 G4","A2 G3 C4 E4","F2 F3 A3 C4","G2 F3 B3 D4"]
    b = ["E3 G3 B3 E4","A2 G3 C4 E4","D3 F3 A3 C4","G2 F3 B3 D4"]
    c = ["F2 F3 A3 C4","G2 F3 B3 D4","E3 G3 B3 E4","A2 E3 A3 C4"]
    s.chords(piano, a+b+c+a, "0.21.2.1", .28)
    s.tune(piano, "E5:1 G5:.5 E5:.5 C5:2  -:1 D5:.5 E5:.5 A4:2  A4:.5 C5:.5 D5:1 C5:2  D5:3 -:1 "
                  "B4:1 E5:.5 D5:.5 B4:2  C5:1 B4:.5 A4:.5 G4:2  F4:.5 A4:.5 C5:1 E5:1 D5:1  B4:3 -:1 "
                  "A4:1 C5:1 F5:1.5 E5:.5  D5:2 B4:1 G4:1  G4:1 B4:1 E5:1.5 D5:.5  C5:3 -:1 "
                  "E5:1 G5:.5 E5:.5 C5:2  -:1 D5:.5 E5:.5 A4:2  A4:.5 C5:.5 E5:1 D5:1 B4:1  C5:3 -:1", .42)
    s.hits({"x":CHALK}, "..x...x.", .09)
    return s.done(1.2,.4)


def ttt_play():
    s = Loop(72, 14)
    c = ["C3 G3 E4","A2 E3 C4","F2 C3 A3","G2 D3 B3","E3 B3 G4","A2 E3 C4","D3 A3 F4","G2 D3 B3","F2 C3 A3","E3 B3 G4","A2 E3 C4","D3 A3 F4","G2 D3 B3","G2 F3 B3"]
    s.chords(piano, c, "0..1..2.", .3)
    s.tune(piano, "-:4 -:2 E5:1 C5:1  -:4 -:2 D5:2  -:4 -:2 C5:1 B4:1  -:4 D5:1 B4:1 -:2  -:4 -:2 G4:1 B4:1  C5:2 -:2 -:4 D5:2 -:2 -:4", .26)
    return s.done(1.8,.6)


def dots_menu():
    s = Loop(96, 16)
    a = ["G2 G3 B3 D4","E3 G3 B3 E4","C3 G3 C4 E4","D3 F#3 A3 D4"]
    b = ["B2 F#3 B3 D4","E3 G3 B3 E4","A2 G3 C4 E4","D3 F#3 A3 C4"]
    c = ["C3 G3 C4 E4","D3 F#3 A3 D4","B2 F#3 B3 D4","E3 G3 B3 E4"]
    s.chords(kalimba, a+b+c+a, "0.2.1.3.", .36)
    s.tune(kalimba, "D5:.5 B4:.5 D5:1 G5:2  F#5:.5 G5:.5 E5:1 B4:2  C5:.5 E5:.5 G5:1 E5:2  D5:3 -:1 "
                    "D5:.5 F#5:.5 B5:1 A5:2  G5:.5 F#5:.5 E5:1 B4:2  C5:1 E5:1 A5:1.5 G5:.5  F#5:3 -:1 "
                    "E5:1 G5:1 C5:2  D5:1 F#5:1 A4:2  B4:1 D5:1 F#5:1 D5:1  E5:3 -:1 "
                    "D5:.5 B4:.5 D5:1 G5:2  F#5:.5 G5:.5 E5:1 B4:2  C5:.5 E5:.5 D5:1 C5:1 A4:1  B4:1 A4:1 G4:2", .45)
    s.hits({"x":PENCIL}, "x...x.x.", .08)
    return s.done(.9,.3)


def dots_play():
    s = Loop(76, 14)
    c = ["G2 D3 B3","E3 B3 G4","C3 G3 E4","D3 A3 F#4","B2 F#3 D4","E3 B3 G4","A2 E3 C4","D3 A3 F#4","C3 G3 E4","B2 F#3 D4","E3 B3 G4","A2 E3 C4","D3 A3 F#4","D3 A3 C4"]
    s.chords(kalimba, c, "0..1.2..", .36)
    s.tune(kalimba, "-:4 -:2 D5:1 B4:1  -:4 -:2 A4:2  -:4 -:2 E5:1 B4:1  -:4 A4:1 F#4:1 -:2  -:4 -:2 D5:1 F#5:1  E5:2 -:2 -:4 A4:2 -:2 -:4", .3)
    s.hits({"x":PENCIL}, "x...............", .06)
    return s.done(1.5,.5)


def guess_menu():
    s = Loop(88, 16)
    a = ["Bb2 F3 D4","G2 G3 Bb3 D4","Eb3 G3 C4","F3 A3 C4"]
    b = ["D3 F3 A3","G2 G3 Bb3 D4","C3 G3 Eb4","F3 A3 Eb4"]
    c = ["Eb3 G3 Bb3","F3 A3 C4","D3 F3 A3","G2 G3 Bb3 D4"]
    s.pad(brass, a+b+c+a, .17)
    up = lambda q: [" ".join(n[:-1]+str(int(n[-1])+1) for n in x.split()[-3:]) for x in q]
    s.chords(celesta, up(a+b+c+a), "0.1.2.1.", .17)
    s.tune(brass, "F4:1 Bb4:1 D5:2  Bb4:1 A4:1 G4:2  G4:1 C5:1 Eb5:1.5 D5:.5  C5:3 -:1 "
                  "A4:1 D5:1 F5:2  D5:1 C5:1 Bb4:2  C5:1 Eb5:1 D5:1 C5:1  A4:3 -:1 "
                  "G4:1 Bb4:1 Eb5:2  C5:1 A4:1 F4:2  F4:1 A4:1 D5:1.5 C5:.5  Bb4:3 -:1 "
                  "F4:1 Bb4:1 D5:2  Bb4:1 A4:1 G4:2  Eb5:1 D5:1 C5:1 A4:1  Bb4:3 -:1", .26)
    s.hits({"i":TICK,"o":TOCK}, "i.o.", .12)
    return s.done(1.4,.4)


def guess_play():
    s = Loop(66, 12)
    c = ["G2 D3 Bb3","Eb3 Bb3 G4","C3 G3 Eb4","D3 A3 F4","G2 D3 Bb3","Bb2 F3 D4","Eb3 Bb3 G4","D3 A3 F#4","C3 G3 Eb4","G2 D3 Bb3","Eb3 Bb3 G4","D3 A3 F#4"]
    s.pad(brass, c, .15)
    s.tune(celesta, "-:4 -:2 Bb4:1 D5:1  -:4 A4:2 -:2  -:4 -:2 F5:1 D5:1  -:4 F#4:1 A4:1 -:2  -:4 -:2 D5:1 Bb4:1  G4:2 -:2 A4:2 -:2", .3)
    s.hits({"i":TICK,"o":TOCK}, "i.o.", .1)
    return s.done(1.9,.5)


def snake_menu():
    s = Loop(116, 20)
    a = ["C3","A2","F2","G2"]; b = ["E3","A2","D3","G2"]; c = ["F2","G2","E3","A2"]
    s.chords(bleep, a+b+a+c+a, "0..0..0.", .17)
    A = ("E5:.5 G5:.5 E5:1 C5:2  D5:.5 E5:.5 C5:1 A4:2  A4:.5 C5:.5 F5:1 E5:1 C5:1  D5:3 -:1 ")
    s.tune(bleep, A + "G5:.5 E5:.5 B4:1 E5:2  C5:.5 E5:.5 A5:1 G5:2  F5:1 D5:1 A4:1 C5:1  B4:3 -:1 " + A +
                  "A4:.5 C5:.5 F5:1 A5:2  G5:.5 F5:.5 D5:1 B4:2  E5:1 G5:1 B4:1 D5:1  C5:3 -:1 " 
                  "E5:.5 G5:.5 E5:1 C5:2  D5:.5 E5:.5 C5:1 A4:2  A4:.5 C5:.5 E5:1 D5:1 B4:1  C5:3 -:1", .24)
    s.hits({"x":BLIP}, "..x...x.", .07)
    return s.done(.5,.15)


def snake_play():
    s = Loop(104, 16)
    b = ["A2","A2","F2","G2","A2","C3","D3","E3"]*2
    s.chords(soft, b, "0.0.0.0.", .3)
    s.tune(soft, "-:2 A4:.5 C5:.5 E5:1  -:4 -:2 A4:.5 C5:.5 F5:1  D5:1 -:3 -:2 E5:.5 C5:.5 A4:1  -:2 G4:1 C5:1  D5:1 -:1 F5:1 -:1  E5:2 -:2 "
                 "-:2 E5:.5 D5:.5 C5:1  A4:1 -:3 -:2 F4:.5 A4:.5 C5:1  B4:1 -:3 -:2 A4:.5 C5:.5 E5:1  G5:1 -:1 E5:1 -:1  F5:1 D5:1 A4:1 -:1  B4:1 G#4:1 E4:2", .3)
    s.hits({"x":BLIP}, "..x.", .05)
    return s.done(.5,.18)


if __name__ == "__main__":
    root = Path(__file__).parent.parent
    games = (("tic-tac-toe/tictactoe", "ttt"), ("dots-and-boxes/dots", "dots"),
             ("guess-the-number/safe", "guess"), ("snake/lcd", "snake"))
    for pair in (("win", "lose"), ("menu", "play")):
        rng = np.random.default_rng(7)                 # each pair of loops always comes out the same
        for folder, tag in games:
            out = root / folder / "sounds" / "music"
            out.mkdir(exist_ok=True)
            for name in pair:
                x = globals()[f"{tag}_{name}"]() * (.7 if name == "play" else 1)
                with sf.SoundFile(out / f"{name}.ogg", "w", RATE, 1, format="OGG", subtype="VORBIS",
                                  compression_level=.6) as f:
                    for i in range(0, len(x), 4096):   # libsndfile can crash on one long write
                        f.write(x[i:i + 4096])
                print(folder, name, f"{len(x) / RATE:.1f}s")
