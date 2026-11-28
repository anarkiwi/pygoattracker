"""The relocator defines of a song's GoatTracker 2 playroutine.

:func:`full` keeps every feature's code; ``FEATURES`` names the features and the
defines each clears.
"""

from __future__ import annotations

from pygoattracker import typed as T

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


def full(subtunes: int = 2) -> dict:
    """The defines of a build with every feature's code (NUMSONGS at least 2)."""
    return dict.fromkeys(SWITCHES, 0) | {"NOEFFECTS": 0, "NUMSONGS": max(2, subtunes)}
