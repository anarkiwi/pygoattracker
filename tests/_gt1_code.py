"""GoatTracker V1.x playroutine code for tests, never committed: the archive
builds assembled from the fixture-cached sources, the others extracted from a
pinned HVSC tune of that release.
"""

from __future__ import annotations

import io
import zipfile
from functools import lru_cache

from jennings.dasm import assemble
from pysidtracker import SidImage
from pysidtracker.testing import resolve_tune

from pygoattracker.gt1 import extract_code, find_player, register_code
from pygoattracker._gt1_builds import PLAYERS
from tests._fixture_cache import gt1_archive

_V153 = ("goattrk.zip", "src/player1.s")
_V14B = "goattracker_v1.4b.zip"
_V125 = "goatold.zip"
# name -> (archive, member) of each build its archive holds as source.
ARCHIVE = {
    "1.53": _V153,
    "1.4b": (_V14B, "SRC/PLAYER1.S"),
    "1.4b-hr1": (_V14B, "SRC/PLAYER4.S"),
    "1.4b-multi": (_V14B, "SRC/PLAYER3.S"),
    "11.1": (_V125, "SRC/PLAYER1.S"),
    "11.2": (_V125, "SRC/PLAYER2.S"),
    "11.3": (_V125, "SRC/PLAYER3.S"),
    "11.4": (_V125, "SRC/PLAYER4.S"),
    "11.5": (_V125, "SRC/PLAYER5.S"),
}
# name -> an HVSC tune packed with that build.
TUNES = {
    "1.52": "DEMOS/A-F/Beautiful_Day.sid",
    "1.51": "MUSICIANS/F/Finnr/H-Fusion.sid",
    "1.50b": "MUSICIANS/D/Dexter/Menace47.sid",
    "1.50": "MUSICIANS/B/Bayliss_Richard/Ann_Gong.sid",
    "0.96": "MUSICIANS/C/Cadaver/GoatTracker_example_MW1_title.sid",
    "1.01": "DEMOS/G-L/Kaori_360.sid",
    "1.1": "MUSICIANS/H/Hoffmann_Michal/Disco_Fever.sid",
    "1.15": "MUSICIANS/J/Jean_Nine/Kaakkuri_Beats.sid",
    "1.16": "DEMOS/G-L/Improper_C0nnections.sid",
    "1.21": "MUSICIANS/H/Hukka/Plaah.sid",
    "1.22": "MUSICIANS/H/Hukka/Bee.sid",
}


def _source(archive: str, member: str) -> str:
    with zipfile.ZipFile(io.BytesIO(gt1_archive(archive))) as zf:
        return zf.read(member).decode("latin-1")


def source_of(name: str) -> str:
    """The dasm source of archive build ``name``."""
    return _source(*ARCHIVE[name])


@lru_cache(maxsize=None)
def code_of(name: str) -> bytes:
    """The assembled code of playroutine ``name``."""
    if name in ARCHIVE:
        return assemble(source_of(name)).code
    image = SidImage.from_bytes(resolve_tune(TUNES[name]).read_bytes())
    found = find_player(image.mem)
    assert found is not None and found.ref.name == name, TUNES[name]
    return extract_code(image.mem, found)


def register_all() -> None:
    """Register every build's code with :func:`pygoattracker.gt1.register_code`."""
    for name in PLAYERS:
        register_code(name, code_of(name))
