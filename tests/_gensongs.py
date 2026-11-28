"""Seeded GoatTracker 2 songs of chosen features, for the packer's tests.

:class:`Gen` draws a :class:`~pygoattracker.typed.TypedSong` from a random stream using
exactly the given features (:data:`pygoattracker.gt2defines.FEATURES`), each at least once.
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np

from pygoattracker import typed as T
from pygoattracker.gt2defines import COMMANDS, FEATURES, closure
from pygoattracker.model import Orderlist, PlayPattern, Repeat, Subtune, Transpose

WAVE_COMMANDS = ("portamento", "vibrato", "setad", "setsr", "setwave", "setcutoff")
# Per size class: the ranges of patterns, pattern rows, orderlist entries and table rows.
SIZES = {
    "tiny": {"patterns": (1, 1), "rows": (1, 4), "orders": (1, 1), "table": (1, 2)},
    "small": {"patterns": (1, 3), "rows": (4, 12), "orders": (1, 3), "table": (1, 3)},
    "medium": {"patterns": (2, 6), "rows": (8, 32), "orders": (2, 6), "table": (2, 4)},
    "large": {
        "patterns": (4, 12),
        "rows": (16, 64),
        "orders": (4, 16),
        "table": (2, 6),
    },
}
WAVES = (0x41, 0x21, 0x11, 0x81, 0x51)
HR, NOHR, LEGATO = "hr", "nohr", "legato"


def sweep():
    """The feature sets of the sweep: none, then one feature more at a time."""
    names = list(FEATURES)
    return [closure(names[:k]) for k in range(len(names) + 1)]


class Gen:  # pylint: disable=too-many-instance-attributes
    """One song's tables, instruments and patterns from `rng`, using exactly `features`;
    `full` keeps an instrument of every class."""

    def __init__(self, rng, size, features, full):
        self.rng, self.size, self.tiny = rng, SIZES[size], size == "tiny"
        self.features = frozenset(features)
        self.wave, self.pulse, self.filter, self.speed = [], [], [], []
        self.kinds = {}
        classes = [HR, HR]
        classes += [NOHR] if full or NOHR in self.features else []
        classes += [LEGATO] if full or LEGATO in self.features else []
        self.instruments = [self.instrument(k, c) for k, c in enumerate(classes)]
        self.playable = [
            k + 1 for k, c in enumerate(classes) if c == HR or c in self.features
        ]

    def has(self, feature):
        """Whether the song uses `feature`."""
        return feature in self.features

    def _int(self, lo, hi):
        """A uniform integer in [lo, hi]."""
        return int(self.rng.integers(lo, hi + 1))

    def _pick(self, seq):
        """A uniform element of `seq`."""
        return seq[int(self.rng.integers(len(seq)))]

    def _span(self, key):
        """A uniform count in the size class's `key` range."""
        return self._int(*self.size[key])

    def loop(self, table, rows, start, rest=1):
        """Append `rows` and an end to `table`: a jump to one of the program's first `rest`
        rows or, outside tiny songs, sometimes a stop; the program's 1-based start."""
        table += rows
        if not self.tiny and self.rng.random() < 0.3:
            table.append(T.Stop())
        else:
            table.append(T.Jump(start + self._int(0, max(0, rest - 1))))
        return start

    def wave_program(self, first):
        """A wavetable program; the `first` one carries every wave feature."""
        start = len(self.wave) + 1
        rows = [
            T.WaveStep(
                T.SetWave(self._pick(WAVES)), T.WaveNote(self._pick((0, 12, 7)), True)
            )
            for _ in range(self._span("table"))
        ]
        if self.has("wavedelay") and (first or self.rng.random() < 0.5):
            rows.insert(1, T.WaveStep(T.Delay(self._int(1, 4)), None))
        if self.has("wavecmd") and (first or self.rng.random() < 0.5):
            rows.insert(1, T.WaveCommand(self.wave_command()))
        if self.rng.random() < 0.3:
            rows.append(T.WaveStep(None, T.WaveNote(self._int(24, 71), False)))
        return self.loop(self.wave, rows, start, len(rows))

    def wave_command(self):
        """A command a wavetable row runs: one of the song's wave command features."""
        names = [f for f in WAVE_COMMANDS if self.has(f)]
        return self.command(self._pick(names)) if names else T.DoNothing(0)

    def pulse_program(self):
        """A pulsetable program: a width, then modulation where the song has pulsemod."""
        start = len(self.pulse) + 1
        rows = [T.PulseSet(self._int(0x100, 0xE00))]
        if self.has("pulsemod"):
            hi = 8 if self.tiny else 0x7F
            rows += [
                T.PulseMod(self._int(1, hi), self._pick((-1, 1)) * self._int(1, 0x40))
                for _ in range(self._span("table"))
            ]
        return self.loop(self.pulse, rows, start, len(rows))

    def filter_program(self):
        """A filtertable program: mode, cutoff, then modulation where it has filtermod."""
        start = len(self.filter) + 1
        rows = [
            T.FilterSet(
                self._pick((0x10, 0x20, 0x40)), self._int(0, 15), self._int(1, 7)
            ),
            T.CutoffSet(self._int(0, 0xFF)),
        ]
        if self.has("filtermod"):
            hi = 8 if self.tiny else 0x7F
            rows += [
                T.FilterMod(self._int(1, hi), self._pick((-1, 1)) * self._int(1, 0x20))
                for _ in range(self._span("table"))
            ]
        return self.loop(self.filter, rows, start, 1 if self.tiny else len(rows))

    def speed_row(self, kind):
        """The 1-based speedtable row of a `kind` row (slide, vibrato, funk or calc): one
        made before half the time, or once the table holds 64 rows."""
        made = self.kinds.setdefault(kind, [])
        if made and (len(self.speed) >= 64 or self.rng.random() < 0.5):
            return self._pick(made)
        if kind == "calc":
            row = T.CalculatedSpeed(self._int(0, 3), self._int(0, 4))
        elif kind == "vibrato":
            row = T.FixedSpeed(self._int(1, 8) << 8 | self._int(1, 0x40))
        elif kind == "funk":
            row = T.FixedSpeed(self._int(3, 8) << 8 | self._int(3, 8))
        else:
            row = T.FixedSpeed(self._int(1, 0x200))
        self.speed.append(row)
        made.append(len(self.speed))
        return len(self.speed)

    def slide(self, calc=False):
        """A speed row a slide names: calculated with `calc`, or at random with calcspeed."""
        calc = calc or (self.has("calcspeed") and self.rng.random() < 0.4)
        return self.speed_row("calc" if calc else "slide")

    def instrument(self, k, cls):
        """Instrument `k` of class `cls`; the first carries every instrument feature."""
        first = k == 0
        pulse = self.has("pulse") and (first or self.rng.random() < 0.5)
        filt = self.has("filter") and (first or self.rng.random() < 0.3)
        vib = self.has("instrvib") and (first or self.rng.random() < 0.5)
        firstwave = T.SetWave(0x09)
        if self.has("firstwavecmd") and (first or self.rng.random() < 0.3):
            firstwave = self._pick((None, T.GateOff(), T.GateOn()))
        return T.Instrument(
            attack_decay=self._int(0, 0xFF),
            sustain_release=self._int(0, 0xFF),
            wave_ptr=self.wave_program(first),
            pulse_ptr=self.pulse_program() if pulse else 0,
            filter_ptr=self.filter_program() if filt else 0,
            vibrato_speed=self.speed_row("vibrato") if vib else 0,
            vibrato_delay=self._int(1, 8) if vib else 0,
            gate_timer=self._int(1, 2),
            hard_restart=cls == HR,
            legato=cls == LEGATO,
            first_wave=firstwave,
        )

    def command(self, name):
        """A command of feature `name` with random parameters."""
        if name == "portamento":
            return self._pick((T.PortamentoUp, T.PortamentoDown))(self.slide())
        if name == "toneporta":
            zero = self.has("zerospeed") and self.rng.random() < 0.3
            return T.TonePortamento(0 if zero else self.slide())
        if name in ("tempo", "chantempo"):
            return T.SetTempo(self._int(3, 8), name == "chantempo")
        made = {
            "vibrato": lambda: T.Vibrato(self.speed_row("vibrato")),
            "funktempo": lambda: T.FunkTempo(self.speed_row("funk")),
            "setad": lambda: T.SetAD(self._int(0, 0xFF)),
            "setsr": lambda: T.SetSR(self._int(0, 0xFF)),
            "setwave": lambda: T.SetWave(self._pick(WAVES)),
            "setwaveptr": lambda: T.SetWavePtr(self._pick(_starts(self.wave))),
            "setpulseptr": lambda: T.SetPulsePtr(self._pick(_starts(self.pulse))),
            "setfiltptr": lambda: T.SetFilterPtr(self._pick(_starts(self.filter))),
            "setfiltctrl": lambda: T.SetFilterCtrl(self._int(0, 15), self._int(0, 7)),
            "setcutoff": lambda: T.SetCutoff(self._int(0, 0xFF)),
            "setvolume": lambda: T.SetMasterVolume(self._int(8, 15)),
            "timingmark": lambda: T.TimingMark(self._int(0x10, 0xFF)),
        }
        return made[name]()

    def commands(self):
        """The command features of the song."""
        names = dict.fromkeys((*COMMANDS.values(), "tempo", "chantempo"))
        return [f for f in names if self.has(f)]

    def required(self):
        """The events every song of these features carries at least once."""
        out = [("cmd", f) for f in self.commands()]
        out += [("calc", "portamento")] if self.has("calcspeed") else []
        out += [("zero", "toneporta")] if self.has("zerospeed") else []
        out += [("gate", f) for f in ("keyoff", "keyon") if self.has("gate")]
        out += [("instrument", k) for k in self.playable]
        return out

    def note_row(self, instrument=None):
        """A row keying a note with `instrument` or a playable one."""
        return T.Row(T.Note(self._int(24, 71)), instrument or self._pick(self.playable))

    def event(self, kind, what):
        """The row carrying one required event."""
        if kind == "gate":
            return T.Row(T.KeyOff() if what == "keyoff" else T.KeyOn())
        if kind == "instrument":
            return self.note_row(what)
        if kind == "calc":
            return replace(self.note_row(), command=T.PortamentoUp(self.slide(True)))
        if kind == "zero":
            return replace(self.note_row(), command=T.TonePortamento(0))
        row = self.note_row() if what == "toneporta" else T.Row()
        return replace(row, command=self.command(what))

    def random_row(self):
        """A row of random content within the song's features."""
        r = self.rng.random()
        if r < 0.45:
            row = self.note_row()
        elif self.has("gate") and r < 0.55:
            row = T.Row(self._pick((T.KeyOff(), T.KeyOn())))
        else:
            row = T.Row(length=1 if self.tiny else self._int(1, 4))
        names = self.commands()
        if names and self.rng.random() < 0.25:
            row = replace(row, command=self.command(self._pick(names)))
        return row

    def patterns(self):
        """The patterns: the required events spread over them, the rest random."""
        events = self.required()
        n = self._span("patterns") * (1 if self.tiny else 3)
        rows = max(self._span("rows"), math.ceil(len(events) / n))
        out = [[self.random_row() for _ in range(rows)] for _ in range(n)]
        for k, (kind, what) in enumerate(events):
            out[k % n][k // n] = self.event(kind, what)
        return tuple(tuple(p) for p in out)

    def orderlist(self, patterns, shape, voice):
        """One voice's orderlist over `patterns` patterns: in a tiny song the one pattern
        after `shape` (transpose, repeat), alike on every voice; else every third pattern
        from `voice` (None: none) once, then random ones."""
        if self.tiny:
            entries = [] if shape[0] is None else [Transpose(shape[0])]
            entries += [] if shape[1] is None else [Repeat(shape[1])]
            return Orderlist([*entries, PlayPattern(0)], 0)
        mine = [] if voice is None else list(range(voice, patterns, 3))
        entries = []
        for k in range(max(self._span("orders"), len(mine))):
            if self.has("transpose") and (k == 0 or self.rng.random() < 0.3):
                entries.append(Transpose(self._int(-12, 12)))
            if self.has("repeat") and (k == 0 or self.rng.random() < 0.3):
                entries.append(Repeat(self._int(0, 3)))
            at = mine[k] if k < len(mine) else self._int(0, patterns - 1)
            entries.append(PlayPattern(at))
        return Orderlist(entries, self._int(0, len(entries) - 1))

    def song(self):
        """The TypedSong."""
        patterns = self.patterns()
        subtunes = []
        for sub in range(self._int(2, 3) if self.has("multisong") else 1):
            shape = (
                self._int(-12, 12) if self.has("transpose") else None,
                self._int(0, 3) if self.has("repeat") else None,
            )
            voices = [
                self.orderlist(len(patterns), shape, None if sub else c)
                for c in range(3)
            ]
            subtunes.append(Subtune(voices))
        song = T.TypedSong(
            subtunes=tuple(subtunes),
            patterns=patterns,
            instruments=tuple(self.instruments),
            wavetable=tuple(self.wave),
            pulsetable=tuple(self.pulse),
            filtertable=tuple(self.filter),
            speedtable=tuple(self.speed),
        )
        song.check()
        return song


def _starts(table):
    """The 1-based rows of `table` that start a program."""
    ends = [k + 1 for k, r in enumerate(table) if isinstance(r, (T.Jump, T.Stop))]
    return [1, *(e + 1 for e in ends[:-1])]


def song(size: str, features, seed: int, index: int, full: bool = False) -> T.TypedSong:
    """The song of ``size`` class using ``features`` drawn from stream ``(seed, index)``;
    ``full`` keeps an instrument of every class."""
    rng = np.random.default_rng([seed, index])
    return Gen(rng, size, closure(features), full).song()
