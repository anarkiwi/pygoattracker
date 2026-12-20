# Usage

For reading `.SNG` songs and recovering songs from `.sid` files, see the
[README](../README.md). This document covers the rest of the API. For the format
and data model, see [format.md](format.md).

## Read a song

```python
from pygoattracker import read_sng

song = read_sng("tune.sng")
print(song.name, song.author, song.copyright)

for instrument in song.instruments:
    print(instrument.name, hex(instrument.attack_decay))

# Patterns are typed rows; orderlists are typed entries.
for row in song.patterns[0].rows[:4]:
    print(row)                      # e.g. "C-4 01000"
print(song.subtunes[0].channels[0].entries)
```

`read_sng` accepts a path, bytes, or a binary file object.

## GoatTracker V1.x packed tunes

```python
from pygoattracker import Gt1Player, decompile_gt1

gt1 = decompile_gt1(open("tune.sid", "rb").read(), subtune=0)
print(gt1.player, len(gt1.patterns), gt1.orderlists[0])
grid = Gt1Player(gt1, subtune=0).render_grid(500)   # 25 SID registers per frame
address, data = gt1.pack()                          # the packed bytes again
```

See [gt1.md](gt1.md) for the supported playroutines.

## Generate seeded songs

```python
from pygoattracker import gensongs

song = gensongs.song("small", ("pulsemod", "vibrato"), seed=5, index=0)
```

`song` returns a `TypedSong` using the requested features and their dependencies.
Choose a size from `gensongs.SIZES` (`tiny`, `small`, `medium`, `large`). The seed
and index select a reproducible random stream. Use `full=True` to include an
instrument of every restart class. `gensongs.sweep()` yields feature sets
from the empty set through all features in definition order.

## Build a song from scratch

```python
from pygoattracker import (
    Instrument, Pattern, Row, Song, write_sng,
)
from pygoattracker.constants import note_value

song = Song(name="DEMO", author="ME", copyright="2026")

# A pulse waveform program: one wavetable row + stop.
wave_ptr = song.wavetable.add(0x41, 0x00)
song.wavetable.add(0xFF, 0x00)

song.instruments.append(
    Instrument(
        attack_decay=0x09,
        sustain_release=0x00,
        wave_ptr=wave_ptr,
        gateoff_timer=2,
        first_wave=0x09,           # test+gate on the init frame
        name="LEAD",
    )
)

pattern = Pattern.empty(16)
pattern.rows[0] = Row(note=note_value("C-4"), instrument=1)
pattern.rows[8] = Row(note=note_value("G-4"), instrument=1)
song.patterns = [pattern]

write_sng(song, "demo.sng")        # loads in GoatTracker 2
```

The writer validates format limits and references before emitting anything.

## Play a song: SID register writes

`Player` runs the playspec of the packed GoatTracker 2 playroutine on the song
packed as the relocator packs it; it is a `pysidtracker.playspec.SpecPlayer`, a
[`pysidtracker.MemPlayer`](https://github.com/anarkiwi/pysidtracker), so it inherits the base per-frame machinery — `play_frame` (this frame's changed
`(reg, value)` writes), `render_grid` (forward-filled 25-register per-frame grid,
`$D400..$D418`) and `iter_frames`:

```python
from pygoattracker import Player, read_sng

player = Player(read_sng("tune.sng"), subtune=0)
for _ in range(50 * 60):                  # one minute at 50 Hz
    for reg, value in player.play_frame():
        print(f"${0xD400 + reg:04X} = ${value:02X}")

grid = Player(read_sng("tune.sng")).render_grid(250)   # 250 x 25 register grid
```

The packed player never stops, so a render runs for the frames asked. Playback
options default to the editor's; a `Build` (or its field names as
keywords, which override it) selects others:

```python
from pygoattracker import Build

Player(song, build=Build(adparam=0x0F00, simplepulse=True))
Player(song, adparam=0x0F00, simplepulse=True)          # the same player
```

A decompiled `.sid` plays as its own player build (hard-restart ADSR, default
tempo, init state, frequency table, pulse code):

```python
from pygoattracker import decompile_sid

grid = decompile_sid("tune.sid", subtune=0).player().render_grid(250)
```

The render is validated byte-exactly against a `sidplayfp` oracle — see
[oracle-testing.md](oracle-testing.md).

## Pack a song with the real playroutine

`pack_song` lays a song out as GoatTracker's relocator does and assembles
GoatTracker 2.76's `player.s` after it, giving a memory image whose 6502 plays the
song as `Player` does (their SID register writes are equal frame for frame from the
second call on; the first only initialises the song):

```python
from pygoattracker import pack_song, read_sng

packed = pack_song(read_sng("tune.sng"), mode="tailored")
open("tune.sid", "wb").write(packed.sid(name="tune"))   # one PSID song per subtune
packed.load, packed.init, packed.play                   # $1000, mt_init, mt_play
packed.layout.code                                      # the playroutine's [start, end)
packed.layout.tables                                    # every table it reads
packed.as_dict()                                        # entries, defines, layout as JSON
```

`mode` chooses the relocator defines (`defines={"NOPULSE": 1, ...}` go over them):

- `full`: every feature's code is compiled in, so the playroutine's bytes are
  the same for every song with the same instrument classes (the counts of hard
  restart, no hard restart and legato instruments are defines, as are the
  default tempo and the hard-restart ADSR).
- `tailored`: the defines greloc derives from the song (`gt2defines.tailored`):
  each feature the song does not use is removed (`gt2defines.uses` lists the ones
  it does), `NUMSONGS` is its subtunes, and `NOEFFECTS` is set where it runs no
  command. A `NOEFFECTS` build reads the vibrato of the instrument playing now
  rather than the one latched when the note started, as greloc's does; `Packed.build`
  is the `Build` for the `Player` that plays the image (`live_vibrato`).
- `spec`: the defines of the spec's own image, over which only `defines` apply
  (the proof builds of `docs/spec-coverage.md`).

The packer refuses (`PackError`) defines that remove code the song needs
(`NOPULSE` for a song with pulse programs, `NOEFFECTS` for one with commands,
`NOWAVEDELAY` for one with wavetable delays) and the relocator options it does not
represent: `FIXEDPARAMS` and its `FIRSTWAVEPARAM`/`GATETIMERPARAM`, `SIMPLEPULSE`,
`FIRSTNOTE` (a trimmed frequency table, or a song carrying one), `SOUNDSUPPORT` and
`VOLSUPPORT`, and a song with a tuning of its own. Dropped instrument columns and
the relocator's tiling of the song and pattern tables are never produced: the
columns, the four tables (256 bytes each, with `NOWAVEDELAY` waveforms packed
without the delay shift as greloc packs them) and the pointer tables are always
laid out in full. `strict=False` skips the refusals for builds whose defines the caller vouches for.
`decompile_sid` does not read these images (`SidParseError: song and pattern tables
do not tile one block`): it needs the song and pattern pointer columns
tiled one after another as the relocator emits them, while the packer places each in a
slot of its own (and the instrument columns and tables likewise).

`Packed.layout` lists the playroutine's code range and every table it reads as
`Span(name, address, length, kind)`: the nine instrument columns, the wave, pulse,
filter and speed tables (a speed table starts at its zero entry, the byte before its
label), the song and pattern pointer tables, the frequency tables, each orderlist
and pattern, and the constant tables inside the code (`mt_tick0jumptbl`,
`mt_effectjumptbl`, `mt_funktempotbl`). `Layout.holds(address)` tests membership.

The playroutine source is not vendored. GoatTracker 2 is distributed under the GPL;
`player.s` carries its own notice (free use of the source and of the binaries made from
it), but the package is Apache-2.0 and keeps no copy of it. `pack_song` reads
`src/player.s` of the GoatTracker 2.76 release (CSDb release 204226) from
pysidtracker's native fixture cache, resolved by the SHA-256 the committed manifest
`src/pygoattracker/native_fixtures.txt` records. A cold cache raises `CsdbFetchError`
naming the command that fills it:

```bash
pysid-fixtures fetch $(python -c "from pygoattracker import gt2sources; print(gt2sources.native_manifest())")
```

`cache_dir=` names another cache root. `source=` instead takes the playroutine's
text, the path of a `player.s` (with `release=` naming the release whose behaviour it
has), a parsed tree, or the name of a pinned release (`gt2stereo_277/player`, which six
channels need). The tests skip while the cache is cold.

## Write a SID register log

```python
from pygoattracker import iter_register_writes, write_reglog, read_sng
from pygoattracker.reglog import REGLOG_HEADER

song = read_sng("tune.sng")
writes = iter_register_writes(song, until_loop=True)
write_reglog(writes, "tune.reglog", header=REGLOG_HEADER)
```

Logs load straight into pandas:

```python
import pandas as pd

df = pd.read_csv(
    "tune.reglog", sep=" ", comment="#", names=["clock", "reg", "val"]
)
```

`read_reglog` reads the format back as a list of `RegWrite` tuples.

## Render through an emulated SID

```python
from pygoattracker import read_sng, render_wav

render_wav(read_sng("tune.sng"), "tune.wav", seconds=60, model="8580")
```

## NinjaTracker 2

```python
from pygoattracker import read_nt2, write_nt2

song = read_nt2("tune")            # files saved by the C64 editor
print(song.hr_param, song.first_wave)
for command in song.commands:      # NT2 commands double as instruments
    print(command.name, hex(command.attack_decay))
for row in song.patterns[0].rows[:4]:
    print(row)                     # e.g. "C-2 01 08"
write_nt2(song, "tune.out")
```

### Convert GoatTracker songs to NinjaTracker 2

```python
from pygoattracker import gt_to_nt2, read_sng, write_nt2

song = read_sng("tune.sng")
report = []
converted = gt_to_nt2(song, errors="drop", report=report)
write_nt2(converted, "tune.nt2")
print(report)   # one line per feature NinjaTracker cannot express
```

See [format.md](format.md) for the conversion's mapping rules and limits.

## Command line

```bash
pygoattracker info tune.sng        # also detects NinjaTracker 2 and GTS! (GoatTracker 1.x) files
pygoattracker reglog tune.sng tune.reglog --seconds 30
pygoattracker wav tune.sng tune.wav --seconds 30 --model 6581
pygoattracker nt2 tune.sng tune.nt2 --lenient
pygoattracker sid2sng tune.sid tune.sng   # decompile a packed GoatTracker .sid
pygoattracker sng2sid tune.sid tune.sng out.sid  # a .sng or song text into tune.sid's player
pygoattracker text tune.sng tune.txt     # the song in its grammar, GT2 or V1.x (docs/grammar.md)
pygoattracker fromtext tune.txt tune.sng # and back
pygoattracker grammar tune.sid           # pysidtracker grammar, plus V1.x GTS! songs
```

## pysidtracker command line

Installing pygoattracker registers two formats with the generic
[`pysidtracker`](https://github.com/anarkiwi/pysidtracker) tools:
`goattracker2` (GoatTracker 2 packed `.sid`) and `goattracker1` (GoatTracker
V1.x packed `.sid`). The format is picked by recognizing the tune.

```bash
pysidtracker info tune.sid                     # metadata, format, subtunes/patterns/instruments
pysidtracker reglog tune.sid tune.reglog --seconds 30
pysidtracker wav tune.sid tune.wav --seconds 30
pysidtracker grammar tune.sid                  # every packed stream's byte-grammar parse tree
pysidtracker equiv tune.sid out.sid            # exit 0 if both play the same (GT2; docs/grammar.md)
python -m pysidtracker.whydiff tune.sid --format auto   # first divergence vs the 6502 player
python -m pysidtracker.survey run HVSC TUNES --work DIR --format goattracker2
```
