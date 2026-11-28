"""The packer: generated songs packed with the real playroutine play as the spec."""

import io
import json
import zipfile
from dataclasses import replace

import numpy as np
import pytest
from pysidtracker.fixtures import CsdbFetchError, load_manifest
from pysidtracker.header import parse_sid_header
from pysidtracker.irqhost import TunePlayer
from pysidtracker.oracle import EmuPlayer
from pysidtracker.testing import TuneFetchError, whole_song

from pygoattracker import Player, gt2defines, gt2sources
from pygoattracker import constants as C
from pygoattracker import typed as T
from pygoattracker.model import Pattern, Repeat, entry_from_byte
from pygoattracker.pack import MONO, PackError, load_playroutine, pack_song
from pygoattracker.packed import Build, orderlist_bytes, pattern_rows
from pygoattracker.songimage import BASE
from pygoattracker.typed import packed_rows, raw_rows, rows_of
from tests import _gensongs as gen
from tests.conftest import pass_frames

SWEEP = gen.sweep()
NO_COMMANDS = (
    "gate",
    "transpose",
    "repeat",
    "nohr",
    "legato",
    "firstwavecmd",
    "wavedelay",
    "pulse",
    "pulsemod",
    "filter",
    "filtermod",
    "instrvib",
    "multisong",
)


@pytest.fixture(name="release", scope="module", autouse=True)
def fixture_release():
    """GoatTracker 2.76's playroutine from the native cache, a skip while it is cold."""
    try:
        return gt2sources.native_release()
    except TuneFetchError as exc:
        return pytest.skip(f"cannot download: {exc}")


def _frames(song, packed, subtune):
    """The calls of one whole pass of the song's ``subtune``."""
    return whole_song(pass_frames(Player(song, subtune=subtune, build=packed.build)))


def _grid(packed, subtune, frames):
    return np.asarray(TunePlayer(packed.sid(), subtune).render_grid(frames))


def assert_plays_as_spec(song, packed):
    """The packed image's SID registers equal the spec's after the first frame, for
    every subtune over a whole pass of the song."""
    for sub in range(len(song.subtunes)):
        frames = _frames(song, packed, sub)
        player = Player(song, subtune=sub, build=packed.build)
        want = np.asarray(player.render_grid(frames))
        got = _grid(packed, sub, frames)
        assert (want[1:] == got[1:]).all(), sub


@pytest.mark.parametrize("size", ["tiny", "small", "large"])
def test_songs_use_their_features(size):
    """Each sweep song uses exactly the features it was made with, read off its data."""
    for k, feats in enumerate(SWEEP):
        assert gt2defines.uses(gen.song(size, feats, 3, k)) == feats


def test_sweep_adds_one_feature_a_step():
    """The sweep starts plain and adds one feature (with what it needs) per step."""
    assert SWEEP[0] == () and set(SWEEP[-1]) == set(gt2defines.FEATURES)
    for a, b in zip(SWEEP, SWEEP[1:]):
        assert set(a) <= set(b) and len(set(b) - set(a)) <= 1


def test_closure_rejects_unknown():
    """A feature the tables do not know is an error."""
    with pytest.raises(ValueError):
        gt2defines.closure(["nosuch"])
    assert gt2defines.closure(["setpulseptr"]) == ("pulse", "setpulseptr")


@pytest.mark.parametrize("mode", ["full", "tailored"])
@pytest.mark.parametrize("size", ["tiny", "small"])
def test_6502_plays_as_the_spec(mode, size):
    """Every sweep song's packed 6502 equals the spec on every subtune."""
    for k, feats in enumerate(SWEEP[:: 1 if size == "tiny" else 4]):
        song = gen.song(size, feats, 7, k, full=mode == "full")
        assert_plays_as_spec(song, pack_song(song, mode=mode))


def test_6502_plays_as_the_spec_on_larger_songs():
    """Medium songs with every feature play as the spec in both modes."""
    song = gen.song("medium", SWEEP[-1], 5, 1, full=True)
    for mode in ("full", "tailored"):
        assert_plays_as_spec(song, pack_song(song, mode=mode))


def test_full_mode_is_one_playroutine():
    """The full mode's playroutine bytes are the same for songs of any size or
    features with the same instrument classes."""
    codes = {
        pack_song(gen.song(size, feats, 1, k, full=True)).playroutine()
        for size in ("tiny", "medium")
        for k, feats in enumerate(SWEEP[::6])
    }
    assert len(codes) == 1


def test_tailored_removes_code():
    """A plain song's tailored playroutine is smaller than the full mode's, and a
    feature's define comes back when the song uses it."""
    song = gen.song("tiny", (), 0, 0)
    tailored, full = pack_song(song, mode="tailored"), pack_song(song)
    assert len(tailored.playroutine()) < len(full.playroutine())
    assert tailored.defines["NOPULSE"] == 1 and full.defines["NOPULSE"] == 0
    pulse = pack_song(gen.song("tiny", ("pulse",), 0, 0), mode="tailored")
    assert pulse.defines["NOPULSE"] == 0 and pulse.defines["NOVIB"] == 1


def test_noeffects_follows_commands():
    """The tailored mode sets NOEFFECTS exactly where the song runs no command."""
    plain = gen.song("small", NO_COMMANDS, 2, 0)
    assert pack_song(plain, mode="tailored").defines["NOEFFECTS"] == 1
    for feats in (("portamento",), ("wavecmd",), ("tempo",)):
        song = gen.song("small", feats, 2, 0)
        assert pack_song(song, mode="tailored").defines["NOEFFECTS"] == 0


def test_noeffects_vibrato_follows_the_current_instrument():
    """A NOEFFECTS build reads the vibrato of the instrument playing now, as the spec's
    live_vibrato does, so it can differ from the full mode's latched one."""
    differ = 0
    for seed in range(2):
        song = gen.song("tiny", NO_COMMANDS, seed, 12, full=True)
        live = pack_song(song, defines={"NOEFFECTS": 1})
        latched = pack_song(song)
        assert live.build.live_vibrato and not latched.build.live_vibrato
        assert_plays_as_spec(song, live)
        for sub in range(len(song.subtunes)):
            frames = _frames(song, live, sub)
            differ += not (
                _grid(live, sub, frames) == _grid(latched, sub, frames)
            ).all()
    assert differ


def test_nowavedelay_repacks_waveforms():
    """With NOWAVEDELAY the waveforms are packed without the delay shift."""
    song = gen.song("tiny", ("gate",), 0, 1)
    plain, packed = pack_song(song), pack_song(song, mode="tailored")
    assert packed.defines["NOWAVEDELAY"] == 1
    lo = plain.layout.of_kind("table")[0]
    assert lo.name == "mt_wavetbl"
    rows = slice(lo.address - BASE, lo.address - BASE + lo.length)
    shifted = [
        b + 0x10 if C.WAVELASTDELAY < b < C.WAVECMD else b for b in packed.image[rows]
    ]
    assert bytes(shifted) == plain.image[rows]
    assert_plays_as_spec(song, packed)


def test_refusals():
    """Defines that remove code the song needs, and relocator options the packer does
    not represent, are refused; strict off packs them."""
    song = gen.song("small", ("pulse", "wavedelay", "portamento"), 1, 0)
    for define in ("NOPULSE", "NOWAVEDELAY", "NOPORTAMENTO", "NOEFFECTS"):
        with pytest.raises(PackError, match=define):
            pack_song(song, defines={define: 1})
    for define in gt2defines.UNSUPPORTED:
        with pytest.raises(PackError, match=define):
            pack_song(song, defines={define: 1})
    assert pack_song(song, defines={"NOPULSE": 1}, strict=False).defines["NOPULSE"]
    with pytest.raises(PackError, match="NONORMALSPEED"):
        pack_song(song, mode="tailored", defines={"NONORMALSPEED": 1})


def test_refuses_what_song_image_cannot_lay_out():
    """A pulsetable in SIMPLEPULSE form, a trimmed or retuned frequency table and a
    SIMPLEPULSE build are refused."""
    song = gen.song("tiny", (), 0, 0)
    for changed in (
        replace(song, simplepulse=True),
        replace(song, firstnote=4),
        replace(song, freq=(1,) * 128),
    ):
        with pytest.raises(PackError):
            pack_song(changed)
    with pytest.raises(PackError, match="SIMPLEPULSE"):
        pack_song(song, build=Build(simplepulse=True), mode="spec")
    assert pack_song(replace(song, freq=tuple(C.FREQ_TABLE)))


def test_bad_arguments():
    """An unknown mode and a playroutine placed over the song's data are errors."""
    song = gen.song("tiny", (), 0, 0)
    with pytest.raises(ValueError, match="mode"):
        pack_song(song, mode="small")
    with pytest.raises(ValueError, match="runs past"):
        pack_song(song, address=BASE)


def _mem(packed):
    mem = np.zeros(0x10000, np.uint8)
    mem[packed.load : packed.load + len(packed.image)] = np.frombuffer(
        packed.image, np.uint8
    )
    return mem


def _entries(raw):
    """Orderlist entries of packed bytes: a repeat trails the pattern it repeats."""
    out = []
    for b in raw:
        e = entry_from_byte(b)
        if isinstance(e, Repeat) and out:
            out.insert(len(out) - 1, e)
        else:
            out.append(e)
    return out


@pytest.mark.parametrize("mode", ["full", "tailored"])
def test_layout_holds_the_song(mode):
    """The bytes at each layout address read back as the song's data."""
    song = gen.song("medium", SWEEP[-1], 2, 3, full=True)
    packed = pack_song(song, mode=mode)
    mem, lay = _mem(packed), packed.layout
    tables = {t.name: t for t in lay.tables}

    def column(name):
        t = tables[name]
        return mem[t.address : t.address + t.length].tolist()

    ins = packed.song.instruments
    assert column("mt_insad") == [i.attack_decay for i in ins]
    assert column("mt_inssr") == [i.sustain_release for i in ins]
    assert column("mt_inswaveptr") == [i.wave_ptr for i in ins]
    for rows, enc, left, right in (
        (song.pulsetable, T.pulse_bytes, "mt_pulsetimetbl", "mt_pulsespdtbl"),
        (song.speedtable, T.speed_bytes, "mt_speedlefttbl", "mt_speedrighttbl"),
    ):
        cols = [column(left), column(right)]
        if left == "mt_speedlefttbl":
            assert [c[0] for c in cols] == [0, 0]
            cols = [c[1:] for c in cols]
        assert list(zip(*cols)) == [enc(r) for r in rows]
    assert len(column("mt_filttimetbl")) == len(song.filtertable)
    assert len(column("mt_wavetbl")) == len(song.wavetable)
    assert len(column("mt_freqtbllo")) == len(C.FREQ_TABLE)
    for o in lay.orderlists:
        raw = mem[o.address : o.address + o.length].tolist()
        want = song.subtunes[o.subtune].channels[o.channel]
        assert raw == list(orderlist_bytes(want))
        assert raw[-2] == 0xFF and raw[-1] == want.restart
        assert _entries(raw[:-2]) == list(want.entries)
    for k, p in enumerate(lay.patterns):
        rows, end = pattern_rows(mem, p.address)
        assert end == p.address + p.length
        assert tuple(rows) == packed_rows(rows_of(Pattern(raw_rows(song.patterns[k]))))
    pointers = {n: column(n) for n in tables if "tbl" in n and n.endswith(("lo", "hi"))}
    assert len(pointers["mt_songtbllo"]) == len(lay.orderlists)
    assert len(pointers["mt_patttblhi"]) == len(lay.patterns)
    lo, hi = lay.code
    assert packed.image[lo - BASE : hi - BASE] == packed.playroutine()
    assert lo <= packed.init < hi and lo <= packed.play < hi


def test_layout_lists_the_jump_tables():
    """The playroutine's own constant tables are listed, inside the code range, and
    hold the low bytes of the handlers they select."""
    packed = pack_song(gen.song("tiny", (), 0, 0))
    mem, lay = _mem(packed), packed.layout
    const = {s.name: s for s in lay.of_kind("constant")}
    assert {"mt_tick0jumptbl", "mt_effectjumptbl", "mt_funktempotbl"} <= set(const)
    assert const["mt_tick0jumptbl"].length == 16
    assert const["mt_effectjumptbl"].length == 5
    for s in const.values():
        assert lay.code[0] <= s.address and s.address + s.length <= lay.code[1]
    sym = packed.found
    start = const["mt_tick0jumptbl"].address
    assert mem[start] == sym["mt_tick0_0"] & 0xFF
    assert mem[start + 15] == sym["mt_tick0_f"] & 0xFF
    assert mem[const["mt_funktempotbl"].address] == 8


@pytest.mark.parametrize("mode", ["full", "tailored"])
def test_play_reads_only_the_layout(mode):
    """Every load play makes outside the stack, I/O and zero page lies in the playroutine
    or a layout table, orderlist or pattern; every orderlist and pattern is read."""
    song = gen.song("small", SWEEP[-1], 4, 5, full=True)
    packed = pack_song(song, mode=mode)
    lay = packed.layout
    ok = np.zeros(0x10000, bool)
    ok[:0x200] = ok[0xD000:0xE000] = True
    ok[lay.code[0] : lay.code[1]] = True
    for s in lay.spans:
        ok[s.address : s.address + s.length] = True
    outside = {a for a in range(0x10000) if not ok[a]}
    for sub in range(len(song.subtunes)):
        player = EmuPlayer(
            packed.image,
            packed.load,
            packed.init,
            packed.play,
            sub,
            record_reads=outside,
        )
        seen = set()
        for _ in range(_frames(song, packed, sub)):
            player.play_frame()
            seen |= {a for a, _ in player.reads}
        assert not seen, [hex(a) for a in sorted(seen)]


def test_psid_header():
    """The PSID declares one song per subtune and the playroutine's entries."""
    song = gen.song("tiny", ("multisong",), 0, 0)
    packed = pack_song(song)
    head = parse_sid_header(packed.sid("x", "y", "z"))
    assert head.songs == len(song.subtunes) > 1
    assert (head.init_address, head.play_address) == (packed.init, packed.play)
    assert (head.load_address, head.name, head.author) == (packed.load, "x", "y")


def test_layout_is_json():
    """The layout serialises with a table list, orderlists with their subtune and
    channel, and patterns."""
    packed = pack_song(gen.song("small", ("multisong",), 0, 2))
    data = json.loads(json.dumps(packed.as_dict()))
    assert data["code"] == list(packed.code) and data["init"] == packed.init
    assert {t["name"] for t in data["tables"]} >= {"mt_insad", "mt_tick0jumptbl"}
    assert all(o["channel"] in (0, 1, 2) for o in data["orderlists"])
    assert len(data["patterns"]) == len(packed.song.patterns)
    assert data["defines"]["NUMCHANNELS"] == 3


def test_spec_binds_to_the_assembled_playroutine():
    """The spec bound to the packed image plays as the 6502."""
    song = gen.song("small", SWEEP[10], 1, 10)
    packed = pack_song(song, mode="tailored")
    spec = packed.spec(0)
    cpu = TunePlayer(packed.sid(), 0)
    for _ in range(60):
        spec.play_frame()
        cpu.play_frame()
        assert list(spec.regs) == list(cpu.regs)


def test_calls_idle_and_stereo_playroutine():
    """A build that calls play twice a frame has a wrapper as its play; the stereo
    playroutine is chosen for six channels."""
    song = gen.song("tiny", (), 0, 0)
    packed = pack_song(song, build=Build(calls=2, idle=(1,)))
    assert packed.play > packed.found["mt_play"] and packed.channels == (0, 2)
    wide = replace(
        song, subtunes=tuple(replace(s, channels=s.channels * 2) for s in song.subtunes)
    )
    with pytest.raises(PackError, match="stereo"):
        pack_song(wide)
    stereo = pack_song(wide, defines={"NOAUTHORINFO": 1}, source="gt2stereo_277/player")
    assert stereo.found.name == "gt2stereo_277/player"


def test_sources_are_cached_named_parsed_or_read(tmp_path):
    """A playroutine is the cached release, a release name, a parsed tree, source text
    or a player.s path; each assembles the same playroutine."""
    song = gen.song("tiny", (), 0, 0)
    want = pack_song(song).playroutine()
    assert pack_song(song, source=MONO).playroutine() == want
    assert pack_song(song, source=gt2sources.release(MONO)).playroutine() == want
    with zipfile.ZipFile(io.BytesIO(gt2sources.archive("gt2_276.zip"))) as z:
        text = z.read("src/player.s").decode("latin-1")
    path = tmp_path / "player.s"
    path.write_bytes(text.encode("latin-1"))
    assert pack_song(song, source=text, release="gt2_276").playroutine() == want
    assert pack_song(song, source=path, release="gt2_276").playroutine() == want
    assert load_playroutine(path)[0] == MONO
    with pytest.raises(KeyError):
        gt2sources.release("gt2_276/nosuch")


def test_a_cold_cache_says_how_to_fill_it(tmp_path):
    """Without the release in the native cache the error names the fetch command."""
    with pytest.raises(CsdbFetchError, match="pysid-fixtures fetch .*native_fixtures"):
        pack_song(gen.song("tiny", (), 0, 0), cache_dir=tmp_path)


def test_the_manifest_pins_the_release():
    """The committed manifest names GoatTracker 2.76's CSDb release and its SHA-256,
    which the archive the named release reads has."""
    entry = load_manifest(gt2sources.native_manifest())[0]
    assert (entry.release_id, entry.sha256) == (
        "204226",
        gt2sources.ARCHIVES["gt2_276.zip"][1],
    )


def test_archive_reads_a_given_cache(tmp_path):
    """A release archive is cached where the caller says, and verified."""
    cache = tmp_path / "cache"
    data = gt2sources.archive("gt2_276.zip", cache)
    assert (cache / "gt2_276.zip").read_bytes() == data
