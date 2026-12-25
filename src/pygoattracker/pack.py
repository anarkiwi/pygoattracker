"""A song packed with the GoatTracker 2 playroutine assembled from its source.

:func:`pack_song` lays the song's data out as ``song_image`` does and assembles a
release's ``player.s`` after it with the relocator defines of a mode, so the spec and
the 6502 run one memory image. The source is fetched and verified, never shipped.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path

from jennings import dasm
from pypsid import write_psid
from pysidtracker.playspec import SpecPlayer

from pygoattracker import gt2defines, gt2sources, gt2spec
from pygoattracker import constants as C
from pygoattracker.gt2match import Match
from pygoattracker.packed import WAVE_NEW, WAVE_NONE, Build
from pygoattracker.songimage import BASE, Span, song_image
from pygoattracker.typed import TypedSong

_DATA = (
    "mt_insad",
    "mt_inssr",
    "mt_inswaveptr",
    "mt_inspulseptr",
    "mt_insfiltptr",
    "mt_insvibparam",
    "mt_insvibdelay",
    "mt_insgatetimer",
    "mt_insfirstwave",
    "mt_wavetbl",
    "mt_notetbl",
    "mt_pulsetimetbl",
    "mt_pulsespdtbl",
    "mt_filttimetbl",
    "mt_filtspdtbl",
    "mt_speedlefttbl",
    "mt_speedrighttbl",
    "mt_freqtbllo",
    "mt_freqtblhi",
    "mt_songtbllo",
    "mt_songtblhi",
    "mt_patttbllo",
    "mt_patttblhi",
)
CODE = 0x8000
MONO = "gt2_276/player"
MODES = ("full", "tailored", "spec")
_ZP = 0xFC
_ZPGHOST = 0xE0
_JSR, _RTS = 0x20, 0x60
_CONSTANTS = ("mt_tick0jumptbl", "mt_effectjumptbl", "mt_funktempotbl")
_DISPATCH = (
    (
        "mt_tick0_0",
        ("0", "12", "34", "5", "6", "7", "8", "9", "a", "b", "c", "d", "e", "f"),
    ),
    ("mt_effect_0", ("0", "12", "3", "4")),
)
# Relocator options the spec layout does not read, as greloc defaults them.
GRELOC = {
    "SOUNDSUPPORT": 0,
    "VOLSUPPORT": 0,
    "NOSETAD": 0,
    "NOSETSR": 0,
    "NOSETWAVE": 0,
    "NOSETWAVEPTR": 0,
    "NOSETPULSEPTR": 0,
    "NOSETFILTPTR": 0,
    "NOSETFILTCTRL": 0,
    "NOSETFILTCUTOFF": 0,
    "NOSETMASTERVOL": 0,
    "FIRSTWAVEPARAM": 0,
    "GATETIMERPARAM": 0,
}


class PackError(ValueError):
    """The song or defines ask for what the packer does not represent."""


@dataclass(frozen=True)
class Layout:
    """Every table the playroutine reads and its code range ``[start, end)``.

    ``spans`` holds the instrument columns, the wave, pulse, filter and speed tables,
    the song and pattern pointer tables, the frequency tables, each orderlist and
    pattern, and the constant tables inside the code (the jump tables)."""

    code: tuple
    spans: tuple

    def of_kind(self, *kinds) -> tuple:
        """The spans of the given ``kinds``."""
        return tuple(s for s in self.spans if s.kind in kinds)

    @property
    def tables(self) -> tuple:
        """The columns, tables, pointer tables, frequency tables and constants."""
        return self.of_kind("column", "table", "pointer", "frequency", "constant")

    @property
    def orderlists(self) -> tuple:
        """Each orderlist with its end mark and restart byte."""
        return self.of_kind("orderlist")

    @property
    def patterns(self) -> tuple:
        """Each packed pattern with its end mark."""
        return self.of_kind("pattern")

    def holds(self, address: int) -> bool:
        """Whether ``address`` is in the code range or a span."""
        return self.code[0] <= address < self.code[1] or any(
            s.address <= address < s.address + s.length for s in self.spans
        )


@dataclass(frozen=True)
class Packed:
    """A packed song: its memory ``image`` at ``load`` and the 6502 ``init`` and ``play``.

    ``found`` is the assembled playroutine, ``channels`` those its play runs,
    ``entries`` its labelled instructions, ``defines`` what it was assembled with,
    ``song`` the song as laid out (instruments in greloc's class order) and
    ``build`` the options a :class:`~pygoattracker.player.Player` plays it with."""

    image: bytes
    init: int
    play: int
    found: object
    channels: tuple
    entries: tuple
    defines: dict
    layout: Layout
    song: TypedSong
    build: Build
    load: int = BASE

    @property
    def code(self) -> tuple:
        """The playroutine's ``[start, end)``."""
        return self.layout.code

    def playroutine(self) -> bytes:
        """The playroutine's bytes."""
        lo, hi = self.code
        return self.image[lo - self.load : hi - self.load]

    def sid(self, name: str = "", author: str = "", released: str = "") -> bytes:
        """The image as a PSID of one song per subtune."""
        return write_psid(
            load=self.load,
            init=self.init,
            play=self.play,
            image=self.image,
            name=name,
            author=author,
            released=released,
            songs=max(1, len(self.song.subtunes)),
        )

    def spec(self, subtune: int = 0) -> SpecPlayer:
        """The spec playing ``subtune``, bound to the assembled playroutine."""
        lay = gt2spec.layout(self.found, self.channels)
        return SpecPlayer(
            gt2spec.spec(),
            self.image,
            self.load,
            self.init,
            self.play,
            subtune,
            bind=lambda view, entry: lay,
            entries=lambda view: {self.found["mt_play"]},
        )

    def as_dict(self) -> dict:
        """The entries, defines and layout as JSON-ready data."""

        def row(s: Span) -> dict:
            out = {"name": s.name, "address": s.address, "length": s.length}
            if s.subtune is not None:
                out |= {"subtune": s.subtune, "channel": s.channel}
            return out

        return {
            "load": self.load,
            "init": self.init,
            "play": self.play,
            "code": list(self.code),
            "defines": dict(self.defines),
            "tables": [row(s) | {"kind": s.kind} for s in self.layout.tables],
            "orderlists": [row(s) for s in self.layout.orderlists],
            "patterns": [row(s) for s in self.layout.patterns],
        }


def load_playroutine(
    source=None, release: str | None = None, stereo: bool = False, cache_dir=None
):
    """``(name, (tree, rewritten))`` of a playroutine source.

    None is GoatTracker 2.76 from the native fixture cache (``cache_dir``); a path
    is a ``player.s`` read as ``release``, a ``str`` of source lines its text, any
    other ``str`` a pinned release name (``gt2_255/player``); else a parsed tree."""
    name = f"{release}/player" if release else MONO
    if source is None:
        if stereo:
            raise PackError("six channels need a stereo playroutine as source=")
        return name, gt2sources.native_release(cache_dir)
    if isinstance(source, str) and "\n" not in source:
        return source, gt2sources.release(source)
    if isinstance(source, (os.PathLike, Path)):
        source = Path(source).read_text(encoding="latin-1")
    if isinstance(source, str):
        return name, gt2sources.parse(source)
    return name, source


def assemble(name: str, source: tuple, symbols: dict) -> tuple:
    """``(code, match, entries, data)``: source ``(tree, rewritten)`` assembled with
    ``symbols`` (relocator defines, ``base``, ``zpbase`` and the data labels it
    reads); ``entries`` are the labels on instructions, in address order and
    ``data`` is ``{label: (address, length)}`` of each label's data bytes."""
    symbols = GRELOC | dict(symbols)
    made = dasm.assemble(source[0], symbols)
    end = made.origin + len(made.code)
    found = symbols | made.labels | made.equates
    match = Match(name, made.origin, end, found, {}, frozenset(made.labels))
    entries = tuple(sorted(set(made.instructions).intersection(made.labels.values())))
    return made.code, match, entries, made.data


def _defines(typed: TypedSong, mode: str, defines) -> dict:
    """The relocator defines of ``mode`` with ``defines`` over them."""
    if mode not in MODES:
        raise ValueError(f"mode {mode!r} is not one of {MODES}")
    base = {
        "full": lambda: gt2defines.full(len(typed.subtunes)),
        "tailored": lambda: gt2defines.tailored(typed),
        "spec": dict,
    }[mode]()
    return base | dict(defines or {})


def _refusals(typed: TypedSong, sym: dict) -> list:
    """What the packer cannot represent or what removes code ``typed`` needs."""
    out = []
    if typed.simplepulse:
        out.append("the song's pulsetable is in SIMPLEPULSE form")
    if typed.firstnote:
        out.append("the song's frequency table is trimmed (FIRSTNOTE)")
    if typed.freq and tuple(typed.freq[: len(C.FREQ_TABLE)]) != tuple(C.FREQ_TABLE):
        out.append("the song has a tuning of its own (a frequency table)")
    return out + gt2defines.problems(typed, sym)


def pack_song(
    song,
    *,
    mode: str = "full",
    defines=None,
    source=None,
    release: str | None = None,
    build: Build | None = None,
    address: int = CODE,
    strict: bool = True,
    cache_dir=None,
) -> Packed:
    """``song`` packed with a playroutine assembled at ``address``.

    ``mode`` is ``full`` (every feature's code), ``tailored`` (the defines greloc
    derives from the song) or ``spec`` (the spec image's); ``defines`` go over it.
    ``strict`` refuses unrepresentable relocator options and defines that remove
    code the song needs; ``source``, ``release``, ``cache_dir`` pick the playroutine
    (:func:`load_playroutine`) and ``build`` the spec's options."""
    build = build or Build()
    typed = song if isinstance(song, TypedSong) else TypedSong.from_song(song)
    given = _defines(typed, mode, defines)
    if "NOEFFECTS" in given:
        build = replace(build, live_vibrato=bool(given["NOEFFECTS"]))
    wave = WAVE_NONE if given.get("NOWAVEDELAY") else WAVE_NEW
    img = song_image(typed, build, wave=wave)
    if strict and (bad := _refusals(typed, img.found.symbols | given)):
        raise PackError("; ".join(bad))
    stereo = img.found.get("NUMCHANNELS", 3) > C.MAX_CHN
    name, tree = load_playroutine(source, release, stereo, cache_dir)
    used = dasm.referenced(tree[0])
    sym = img.found.symbols | given
    symbols = {
        k: v for k, v in sym.items() if k in used and (k.isupper() or k in _DATA)
    }
    zp = _ZPGHOST if symbols.get("ZPGHOSTREGS") else _ZP
    if BASE + len(img.data) > address:
        raise ValueError(f"song data runs past the playroutine at ${address:04X}")
    symbols.update(base=address, zpbase=zp)
    code, found, entries, data = assemble(name, tree, symbols)
    for base, names in _DISPATCH:
        prefix = base[:-1]
        pages = {found.get(prefix + n, found[base]) >> 8 for n in names}
        if pages != {found[base] >> 8}:
            raise PackError(f"{name}: the {prefix}* handlers span pages")
    image = bytearray(img.data)
    first = min(symbols[k] for k in _DATA if k in symbols)
    image[: first - BASE] = bytes(first - BASE)
    image += bytes(address - BASE - len(image)) + code
    play = found["mt_play"]
    if build.calls > 1:
        play = BASE + len(image)
        call = bytes((_JSR,)) + found["mt_play"].to_bytes(2, "little")
        image += call * build.calls + bytes((_RTS,))
    channels = tuple(c for c in range(symbols["NUMCHANNELS"]) if c not in build.idle)
    constants = tuple(
        Span(label, data[label][0], data[label][1], "constant")
        for label in _CONSTANTS
        if data.get(label, (0, 0))[1]
    )
    layout = Layout((found.start, found.end), (*img.spans, *constants))
    defines = {k: v for k, v in symbols.items() if k.isupper()}
    return Packed(
        bytes(image),
        found["mt_init"],
        play,
        found,
        channels,
        entries,
        defines,
        layout,
        img.song,
        build,
    )
