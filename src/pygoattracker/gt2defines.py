"""The relocator defines of a song's GoatTracker 2 playroutine.

:func:`full` keeps every feature's code; :func:`tailored` derives the defines greloc
sets from what :func:`uses` reads off the song's data. :func:`problems` lists where
defines remove code a song needs.
"""

from __future__ import annotations

from pygoattracker import typed as T
from pygoattracker.model import Repeat, Transpose

# {feature: (the defines it clears, the features it needs)}, in definition order.
FEATURES = {
    "gate": (("NOGATE",), ()),
    "transpose": (("NOTRANS",), ()),
    "repeat": (("NOREPEAT",), ()),
    "nohr": ((), ()),
    "legato": ((), ()),
    "firstwavecmd": (("NOFIRSTWAVECMD",), ()),
    "wavedelay": (("NOWAVEDELAY",), ()),
    "wavecmd": (("NOWAVECMD",), ()),
    "pulse": (("NOPULSE",), ()),
    "pulsemod": (("NOPULSEMOD",), ("pulse",)),
    "filter": (("NOFILTER",), ()),
    "filtermod": (("NOFILTERMOD",), ("filter",)),
    "instrvib": (("NOINSTRVIB", "NOVIB"), ()),
    "portamento": (("NOPORTAMENTO",), ()),
    "calcspeed": (("NOCALCULATEDSPEED",), ("portamento",)),
    "toneporta": (("NOTONEPORTA",), ()),
    "zerospeed": (("NOZEROSPEED",), ("toneporta",)),
    "vibrato": (("NOVIB",), ()),
    "setad": (("NOSETAD",), ()),
    "setsr": (("NOSETSR",), ()),
    "setwave": (("NOSETWAVE",), ()),
    "setwaveptr": (("NOSETWAVEPTR",), ()),
    "setpulseptr": (("NOSETPULSEPTR", "NOPULSE"), ("pulse",)),
    "setfiltptr": (("NOSETFILTPTR", "NOFILTER"), ("filter",)),
    "setfiltctrl": (("NOSETFILTCTRL", "NOFILTER"), ("filter",)),
    "setcutoff": (("NOSETFILTCUTOFF", "NOFILTER"), ("filter",)),
    "setvolume": (("NOSETMASTERVOL",), ()),
    "timingmark": (("NOSETMASTERVOL",), ()),
    "tempo": (("NOGLOBALTEMPO",), ()),
    "chantempo": (("NOCHANNELTEMPO",), ()),
    "funktempo": (("NOFUNKTEMPO", "NOGLOBALTEMPO"), ()),
    "multisong": ((), ()),
}
SWITCHES = sorted({d for ds, _ in FEATURES.values() for d in ds} | {"NONORMALSPEED"})
# The relocator options the packer does not represent, each with the data it moves.
UNSUPPORTED = {
    "FIXEDPARAMS": "instruments' gate timer and first wave as immediates",
    "FIRSTWAVEPARAM": "instruments' first wave as an immediate",
    "GATETIMERPARAM": "instruments' gate timer as an immediate",
    "SIMPLEPULSE": "one-byte pulse table rows",
    "FIRSTNOTE": "a trimmed frequency table",
    "SOUNDSUPPORT": "the sound effect entry",
    "VOLSUPPORT": "the volume entry",
}
COMMANDS = {
    T.PortamentoUp: "portamento",
    T.PortamentoDown: "portamento",
    T.TonePortamento: "toneporta",
    T.Vibrato: "vibrato",
    T.SetAD: "setad",
    T.SetSR: "setsr",
    T.SetWave: "setwave",
    T.SetWavePtr: "setwaveptr",
    T.SetPulsePtr: "setpulseptr",
    T.SetFilterPtr: "setfiltptr",
    T.SetFilterCtrl: "setfiltctrl",
    T.SetCutoff: "setcutoff",
    T.SetMasterVolume: "setvolume",
    T.TimingMark: "timingmark",
    T.FunkTempo: "funktempo",
}
_FUNK = 3


def closure(features) -> tuple:
    """``features`` with the features each needs, in definition order."""
    out, todo = set(), list(features)
    while todo:
        f = todo.pop()
        if f not in FEATURES:
            raise ValueError(f"unknown feature {f}")
        if f not in out:
            out.add(f)
            todo += FEATURES[f][1]
    return tuple(f for f in FEATURES if f in out)


def commands(song: T.TypedSong) -> list:
    """Every command the song's patterns and wavetable run."""
    out = [r.command for p in song.patterns for r in p if r.command is not None]
    return out + [r.command for r in song.wavetable if isinstance(r, T.WaveCommand)]


def _speeds(song: T.TypedSong) -> list:
    """The speed rows (0 for none) the song's slides, vibratos and instruments name."""
    slides = (T.PortamentoUp, T.PortamentoDown, T.TonePortamento, T.Vibrato)
    refs = [c.speed for c in commands(song) if isinstance(c, slides)]
    return refs + [i.vibrato_speed for i in song.instruments if i.vibrato_delay]


def _instrument_uses(song: T.TypedSong) -> set:
    """The features the instruments the patterns play use (the first always plays)."""
    out = set()
    played = {1} | {r.instrument for p in song.patterns for r in p if r.instrument}
    for i in (song.instrument(k) for k in sorted(played)):
        out |= {"legato"} if i.legato else {"nohr"} if not i.hard_restart else set()
        out |= set() if isinstance(i.first_wave, T.SetWave) else {"firstwavecmd"}
        out |= {"pulse"} if i.pulse_ptr else set()
        out |= {"filter"} if i.filter_ptr else set()
        out |= {"instrvib"} if i.vibrato_delay else set()
    return out


def _table_uses(song: T.TypedSong) -> set:
    """The features the song's wave, pulse, filter and speed tables use."""
    rows = {
        type(r) for t in (song.wavetable, song.pulsetable, song.filtertable) for r in t
    }
    rows |= {type(r.wave) for r in song.wavetable if isinstance(r, T.WaveStep)}
    kinds = {
        T.WaveCommand: "wavecmd",
        T.Delay: "wavedelay",
        T.PulseMod: "pulsemod",
        T.FilterMod: "filtermod",
    }
    out = {f for k, f in kinds.items() if k in rows}
    for ref in _speeds(song):
        if ref == 0:
            out.add("zerospeed")
        elif isinstance(song.speedtable[ref - 1], T.CalculatedSpeed):
            out.add("calcspeed")
    return out


def uses(song: T.TypedSong) -> tuple:
    """The features ``song`` uses, read off its data as greloc reads it."""
    cmds = commands(song)
    out = {COMMANDS[type(c)] for c in cmds if type(c) in COMMANDS}
    for c in cmds:
        if isinstance(c, T.SetTempo):
            out.add("chantempo" if c.channel else "tempo")
            out |= {"funktempo"} if c.tempo < _FUNK else set()
    notes = {type(r.note) for p in song.patterns for r in p}
    out |= {"gate"} if notes & {T.KeyOff, T.KeyOn} else set()
    entries = {type(e) for s in song.subtunes for o in s.channels for e in o.entries}
    out |= {"transpose"} if Transpose in entries else set()
    out |= {"repeat"} if Repeat in entries else set()
    out |= {"multisong"} if len(song.subtunes) > 1 else set()
    return closure(out | _instrument_uses(song) | _table_uses(song))


def normal_speed(song: T.TypedSong) -> bool:
    """Whether a slide or vibrato names a fixed speed row."""
    table = song.speedtable
    return any(r and isinstance(table[r - 1], T.FixedSpeed) for r in _speeds(song))


def effects(song: T.TypedSong) -> bool:
    """Whether the song's patterns or wavetable run any command."""
    return bool(commands(song))


def full(subtunes: int = 2) -> dict:
    """The defines of a build with every feature's code (NUMSONGS at least 2)."""
    return dict.fromkeys(SWITCHES, 0) | {"NOEFFECTS": 0, "NUMSONGS": max(2, subtunes)}


def tailored(song: T.TypedSong) -> dict:
    """The defines greloc builds ``song``'s playroutine with: each feature the song
    does not use removed, NUMSONGS its subtunes, NOEFFECTS where it runs no command."""
    out = dict.fromkeys(SWITCHES, 1)
    for f in uses(song):
        out.update(dict.fromkeys(FEATURES[f][0], 0))
    out["NONORMALSPEED"] = int(not normal_speed(song))
    out["NOEFFECTS"] = int(not effects(song))
    out["NUMSONGS"] = len(song.subtunes)
    return out


def problems(song: T.TypedSong, defines: dict) -> list:
    """What ``defines`` remove that ``song`` needs, and the relocator options the
    packer does not represent that they set."""
    out = [
        f"{name} is set: {what}"
        for name, what in UNSUPPORTED.items()
        if defines.get(name)
    ]
    for f in uses(song):
        out += [
            f"{d} removes {f}, which the song uses"
            for d in FEATURES[f][0]
            if defines.get(d)
        ]
    if defines.get("NONORMALSPEED") and normal_speed(song):
        out.append("NONORMALSPEED removes the fixed speeds the song names")
    if defines.get("NOEFFECTS") and effects(song):
        out.append("NOEFFECTS removes the commands the song runs")
    return out
