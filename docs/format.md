# GoatTracker format

## Overview

GoatTracker is a family of tracker applications for composing C64/SID music by
Lasse Öörni (Cadaver). pygoattracker implements the GTS5 song format and the
playroutine from first principles, following the GoatTracker 2.76 format
documentation and the packed playroutine `player.s`.

`read_sng` reads every GoatTracker song generation: GTS5/GTS4/GTS3 and GTS2
(early 3-table GoatTracker 2.xx) as the GT2 model, converted on load exactly
as GoatTracker 2.76 imports them, and GTS! (GoatTracker 1.x) natively as a
`Gt1Song`. The GTS2/GTS3 bodies keep the GT2 import path (inline instrument
wavetables, synthesized pulse programs, 0XY-arpeggio extraction) so they play
and write back as GTS5. The three `GTS!` layouts — the V0.9x body (no
restart byte, `$00`-terminated wavetables), the V1.25 musicroutine body, and
the V1.4b–V1.53 body with its 256-byte filtertable — all round-trip byte for
byte with `parse_gts1`/`write_gts1`; `relocate` packs the V1.25 and
V1.4b–V1.53 bodies for `Gt1Player` exactly as the editor's F9 relocator does
(V0.9x is native-only). See [gt1.md](gt1.md#v1x-editor-songs).
`read_sng(data, convert=True)` keeps GoatTracker 2.76's lossy GT2 import of
the V1.4b–V1.53 layout as a `Song`; the V0.9x and V1.25 bodies are native
only. The writer always emits GTS5; GTS5 read → write round trips are
byte-identical.

## Container and detection notes

`.sid` files (PSID/RSID) wrap a 6502 program: the GoatTracker *packed*
playroutine (as produced by `gt2reloc`) followed by the song data.
`decompile_sid` locates that data in the loaded image and inverts it back into a
`Song`. `result.info` carries the note table the packed player reads
(`note_read`) and the playback options it resolves to (`playback`, a `Build`)
for building a matching `Player`.

`GoatTrackerSidParser` (the `goattracker2` [pysidtracker format](usage.md#pysidtracker-command-line))
wraps this: `parse(data, subtune=k)` returns the `DecompiledSid` of subtune `k`,
whose `player()` plays it, and `recognize` returns the frequency-table anchor
only when the image also holds the packed player's pattern-fetch idiom (the
`LDA patttbllo,Y` … `CMP #$40` pattern fetch), since the standard frequency table alone appears
in most trackers' tunes. `Gt1SidParser` (`goattracker1`) does the same for
GoatTracker V1.x tunes, returning a `DecompiledGt1`.

The decompiler reads the frequency table, orderlists, packed patterns,
per-field instrument arrays and the four wave/pulse/filter/speed tables,
reversing greloc's byte transforms to editor form. Where each lies, which
instrument fields are present and the table lengths are read off the player
itself (below).

### Measuring the build by running the player

The greloc defines assembled into the player (`PlayerBuild`: NOWAVEDELAY,
SIMPLEPULSE, the hard-restart ADSR, the `FIRSTNOHRINSTR`/`FIRSTLEGATOINSTR`
instrument classes, `DEFAULTTEMPO`, FIXEDPARAMS, the pulse and realtime
optimizations, the ghost registers and their flush order, the funk tempo
table) are measured, not pattern-matched: `pygoattracker.probe.Bench` plants
chosen song data at the decoded layout, boots the image's own 6502 code on
jennings and reads back its SID writes (every `$20` mirror of `$D400-$D7FF`).
A waveform byte `$51` comes back as `$41` only with `mt_wavexec`'s delay test
in; a set-pulse row's one byte in both pulse registers is SIMPLEPULSE; the
envelope between two notes is the hard restart; a bisection over instrument
numbers finds the class bounds; and so on. A define the planted song cannot
show is None, and only then are NOWAVEDELAY and SIMPLEPULSE inferred from
greloc's optimized-packing rules.

### Reading the layout off the player

gt2reloc shipped many packer/player revisions, and other packers reorder the
data: song and pattern tables away from the frequency table or with their high
columns first, instrument columns in another order, song tables that init
writes, orderlists or patterns outside the loaded image. None of this is
searched for in the image. `pygoattracker.observe.Trace` steps the tune's own
player on jennings and follows every value to the data byte it was loaded from,
through registers, transfers, RAM and the player's self-modified operands
(the filter pointer is stored into an `LDY #imm`). An indexed read then states
which data its index came from, and its operand where the table is:

- **song and pattern tables**: of the pointers `LDA (zp),Y` reads go through,
  the pattern pointer's index is a byte read through the other, the song
  pointer. The init is traced too, so pointers or song data it copies to RAM
  keep their origin (and plants write the copies); the first pointers that tile
  as GoatTracker 2's tables are taken, as another player may run alongside. The operands of the reads that loaded each pointer half are the four
  column bases; they tile one block, which gives the song and pattern counts.
  The lowest song-table index read is the player's own song for the header song
  (so a wrapper's or a module's selection is the player's, not a guess).
- **instrument columns**: a planted note of instrument 1 shows the columns its
  instrument byte indexes (their spacing is the instrument count) and the one
  whose value indexes the wavetable that follows them. The frequency table is
  the one whose bytes reach the frequency registers, and the note table the
  player indexes is the operand of the loads that put them there unchanged.
- **what each column is**: planted again with every other column 1, no
  wavetable and speed commands on the other voices, each is
  told by what the player does with its byte: AD, SR and the first wave by the
  SID register they reach; pulse, filter and vibrato pointers by the table they
  index, the filter's kept globally rather than per voice (read or not: a
  player may store it where nothing reads it, and its table then runs from the
  previous one's end to the orderlists), the speed table last; the vibrato delay by its copy counting down, the gate timer by pairing
  with the first wave.
- **table lengths**: the wave, pulse and filter tables abut, so each starts
  where the previous ends. The last ends where instrument vibrato or a speed
  command reads speed row 1's two columns, else where its row 1's right column
  is read, planted as two set rows. greloc leads the speed columns with a zero row whenever the build
  has a speed effect, which every packed speed row and instrument vibrato
  imply, so the speed table fills the rest up to the first orderlist.

The song data is read from the RAM the player reads after init (booted with
the KERNAL's PAL/NTSC flag the PSID driver sets, which some inits retune by),
so the decompiled song is the one the player plays.

### Binary-relocator players (V2.0-V2.28)

Before V2.29's assembler-based relocator, `greloc.c` patched a prebuilt
`player*.bin` and emitted the player, the instrument columns, the wave, pulse
and filter tables (a speed table too from V2.2), the song and pattern tables,
the orderlists and the patterns, in that order. The song tables therefore
follow the instruments, which the layout reader takes from where the player
reads them (`PackedLayout.binary`); the tables then end at the song table, not at
the first orderlist. What differs from the V2.29+ packer is measured from the
player or taken from the layout, never from the tune's name:

- **columns**: a player with a gate timer and first wave per instrument keeps
  nine; one with the same pair on every instrument keeps seven and holds the two in
  code. A player without a speed table keeps the vibrato delay and then the
  vibrato parameter; one with it, the speed pointer and then the delay.
- **no speed table (before V2.2)**: vibrato, portamento and funktempo parameters
  are the data itself (vibrato's nibbles swapped, funktempo's tempos one less).
  They become speedtable rows as GoatTracker 2.76 makes of them when it loads such a
  song (`legacy.make_speed_entry`), so the decompiled song plays in 2.76's terms.
- **wavetable (before V2.18)**: waveforms are stored as they are, `$01-$07` delay
  and `$08-$0F` are silent waveforms (`probe.PlayerBuild.lowdelay`).
- **instrument vibrato**: the delay is kept as it is and counts down to one, zero
  stops the vibrato (`Build.vibstop`); a note's init leaves the vibrato
  parameter to an effect 0 on its row (`Build.vibinit`, told from a note under
  another effect); the pulse width variable init leaves is not on the chip until a
  pulse program runs (`PlayerState` channel `pulse_init`).

A note below the frequency table reads the player's variables, which change as
it plays; a static table of what the image holds there cannot follow them.

**Out of scope.** GoatTracker **V1.x** (a distinct earlier format, see
[gt1.md](gt1.md)), and players whose sequencer does not read GoatTracker 2's song and
pattern tables (interleaved pointer tables).

Direct-load images decompile with the standard library only. Crunched or
relocated images have their init routine run in a 6502 emulator first (jennings,
via pysidtracker). Container header fields are not trusted; this
detection is provided by the shared
[`pysidtracker`](https://github.com/anarkiwi/pysidtracker) base.

## Data model

- `Song` — name/author/copyright, `instruments`, `patterns`, `subtunes`, and the
  `wavetable`/`pulsetable`/`filtertable`/`speedtable` `Table`s.
- `Instrument` — ADSR (`attack_decay`, `sustain_release`), `wave_ptr`,
  `gateoff_timer`, `first_wave`, `name`.
- `Pattern` — typed `Row`s (note/instrument/command), e.g. `"C-4 01000"`.
- `Subtune` — per-channel orderlists of typed entries (`PlayPattern`, `Repeat`,
  `Transpose`).

The writer validates format limits and references (patterns, instruments, table
pointers) before emitting anything; callers describe content, not bytes.

### Typed model

`TypedSong` (`pygoattracker.typed`) states every byte as the operation
GoatTracker 2.76's readme and `player.s` give it, all frozen dataclasses;
`TypedSong.from_song(song).to_song() == song`, exhaustively over every column's
byte space.

| column | variants |
| --- | --- |
| note | `Note(pitch)`, `Rest`, `KeyOff`, `KeyOn` |
| command (pattern 0XY-FXY, wavetable `$F0-$FE`) | `DoNothing(data)`, `PortamentoUp(speed)`, `PortamentoDown(speed)`, `TonePortamento(speed)`, `Vibrato(speed)`, `SetAD(value)`, `SetSR(value)`, `SetWave(wave)`, `SetWavePtr(row)`, `SetPulsePtr(row)`, `SetFilterPtr(row)`, `SetFilterCtrl(resonance, channels)`, `SetCutoff(cutoff)`, `SetMasterVolume(volume)`, `TimingMark(value)`, `FunkTempo(speed)`, `SetTempo(tempo, channel)` |
| pattern row | `Row(note, instrument, command, length)`: `instrument`/`command` None keep the voice's, `length` the rows a rest spans |
| wavetable | `WaveStep(wave: SetWave \| Delay \| None, note: WaveNote(value, relative) \| None)`, `WaveCommand(command)`, `Jump(row)`, `Stop` |
| pulsetable | `PulseSet(width)`, `PulseMod(time, speed)`; SIMPLEPULSE builds `SimplePulseSet(value)`, `SimplePulseMod(time, step)`; `Jump`, `Stop` |
| filtertable | `FilterSet(passband, resonance, channels)`, `FilterMod(time, speed)`, `CutoffSet(cutoff)`, `Jump`, `Stop` |
| speedtable | `FixedSpeed(value)` (`rate`, `depth`), `CalculatedSpeed(rate, shift)`; `TypedSong.speed(ref)` resolves a command's or an instrument's row, row 0 to `speed0` |
| instrument | `Instrument(…, gate_timer, hard_restart, legato, first_wave: SetWave \| GateOff \| GateOn \| None)` |

`decompile_sid` reads the packed bytes into a `TypedSong` directly
(`DecompiledSid.typed`), folding greloc's transforms into their meaning: the
packed tempo (`t - 1` from 3), `vibdelay - 1`, the wave and filter column
transforms, NOWAVEDELAY, SIMPLEPULSE, the speedtable's row 0, and the
instrument classes (`FIRSTNOHRINSTR`, `FIRSTLEGATOINSTR`) or FIXEDPARAMS'
gate timer and first waveform measured from the player (`PackedInfo.build`, a
`PlayerBuild`).
`DecompiledSid.repack()` re-encodes the typed song with `packed.pack` and lists
every byte that differs from the image: none, for every HVSC tune `decompile_sid`
reads. `PackedInfo.freq_table` is the tuning greloc packed
(`firstnote..lastnote`); `PackedInfo.note_read` is what the packed player reads
for note indexes 0-127, which a `Player` takes as its `freq_table`.
`PackedInfo.state` is the ghost image and the globals the first play call
starts from, in a full-ghosting build (`GHOSTREGS`), whose `mt_play` copies the
previous call's ghost to the SID before it runs: a `Player` given a `state`
outputs each call one call late. `PackedInfo.playback.init_regs` are the SID writes of
the tune's own init routine, which the chip holds until the player overwrites
them. In an image holding several players, the decoded data's own player is the
code between its jump table and its frequency table (`player_span`); an
interrupt-driven tune with no play address is probed through that jump table's
`jmp mt_play`.
`PlayerBuild.resolve` gives the `Build` the `Player` runs with: the editor's
option wherever the player shows no define, plus the options read from the song
data (`simplepulse`, `live_vibrato`, `init_regs`); `PlayerBuild.deftempo` (greloc
`DEFAULTTEMPO`) is its `default_tempo`.

The voice layout is read off the player, not assumed:

- **channels** (`PackedInfo.channels`): the channels the clear loop of the
  song-init call's `mt_init` covers, two 7-byte variable blocks each; 1, 2, 3, 6
  and 9 occur. greloc's song table holds three orderlist pointers a song (a
  player sequencing fewer leaves the rest unread); a stereo packer's holds one
  a channel (`PackedLayout.channels`).
- **idle** channels: those whose orderlist pointer the play never reads.
- **voices**: each channel's register offset from `$D400` (`$20` a chip),
  where a note planted on it alone writes its envelope; `None` where it reaches no
  chip (stores patched out), though it still runs and drives its chip's filter.
  Channels `3n..3n+2` share one filter; the master volume is shared.
- **overlay**: each channel's `(and, or)` on the control byte it writes (a hook
  between the player and the chip), from the bytes its voice holds for waveforms
  setting and clearing every bit, each set by a held wavetable row.
- **player and wrapper** (`DecompiledSid.info.wrap`): a player's jump table is the
  one the tune's init enters last (in the order the traced init first runs each
  instruction), where it jumps into that player's code, so a module bundling
  several players plays the one its song selects; else the last run of jumps
  before its `mt_initchn` whose play entry leads into its code
  (`pysidtracker.codescan.jump_table`) or whose init entry leads to `mt_init`'s
  song store (a wrapper diverts its play). Its play entries are the table's
  (`pysidtracker.codescan.play_entries`), or, where the table's play jump leads
  out of the player into a wrapper, the first call that wrapper makes back into
  it. A header play routine that is not the player's own entry runs as written
  in the 6502 emulator (`pysidtracker.wrap.Wrapped`), and each entry into
  `mt_play` is one `Player.tick` (a wrapper calling it twice is double speed).
  Where the routine's SID writes all fall outside `mt_play`, it flushes a ghost:
  the player is a ghost build whose tick lands in that ghost, flushed when the
  routine says. The build is measured at `mt_play` itself.

### NinjaTracker 2

[NinjaTracker 2](http://covertbitops.c64.org) songs (the C64 editor's `N2` work
files) read and write through their own typed model (`NinjaSong`,
`NinjaCommand`, `NinjaPattern`, `NinjaRow`). NT2 commands double as instruments.
Tracks reuse the typed `PlayPattern`/`Transpose` entries. NinjaTracker
transposes are -64..+63 halftones; byte `$FF` is zero — the format doc's
"$C0 = zero" does not match the player or the example tunes. The writer emits
canonical output: stale editor bytes after pattern terminators are not
preserved, so real files round-trip semantically (byte-identically when they
carry no stale bytes). There is no NinjaTracker playroutine port; parsing and
writing only.

`gt_to_nt2` converts GoatTracker songs to NinjaTracker 2. NinjaTracker has no
tempo, so conversion replays the playroutine's sequencer/tempo logic (funktempo
and FXY commands included) to bake every row's frame count into NinjaTracker
durations; rests merge into the previous row and long holds split into
continuation rows. The song is simulated for two full loops and must play both
identically. Instruments become commands (vibrato folds into the wavetable),
toneportamento becomes NinjaTracker's slide-to-target, 4XY vibrato and 8/9/AXY
pointers become synthesized legato commands, and 5/6XY become ADSR commands.
`errors="strict"` (default) raises `ConversionError` on anything inexpressible
(free 1/2XY portamento, 7XY/BXY/CXY/DXY, wavetable command execution, notes
below C-1, non-uniform hardrestart setups); `errors="drop"` drops and reports
them instead. Some mappings are inherently approximate: pulse widths quantize to
NinjaTracker's mirrored 8-bit register, filter resonance couples to the
passband, and vibrato parameters map by analogy.

### Packed image layout

`pack_song` places the song at `$1000` (`songimage.BASE`) in the order greloc emits
it, each table in a fixed slot, and the assembled playroutine at `$8000` after it:

| Data | Size | Label |
| --- | --- | --- |
| instrument columns, in greloc's class order: AD, SR, wave, pulse, filter pointers, vibrato parameter and delay, gate timer, first wave | 64 bytes each | `mt_insad` ... `mt_insfirstwave` |
| wave, pulse, filter and speed tables, left then right column; a zero entry, then rows from 1 | 256 bytes each | `mt_wavetbl`/`mt_notetbl`, `mt_pulsetimetbl`/`mt_pulsespdtbl`, `mt_filttimetbl`/`mt_filtspdtbl`, `mt_speedlefttbl`/`mt_speedrighttbl` (the label is row 1) |
| note frequencies, low then high | 128 bytes each | `mt_freqtbllo`, `mt_freqtblhi` |
| orderlist pointers (a subtune's three or six voices in turn), then pattern pointers, low then high | 256 bytes each | `mt_songtbllo/hi`, `mt_patttbllo/hi` |
| orderlists, each ending `$FF` and its restart position | | |
| packed patterns, each ending `$FF` | | |

The layout the packer returns (`Packed.layout`) lists what the playroutine reads
(rows rather than slots) and the playroutine's code range, which holds its
variables and its own constant tables: the tick-0 and effect jump tables (the low
bytes of the handlers a command selects, whose handlers share one page) and the
funk tempo pair. The bytes before the first column are zero.

## Player and playback notes

The player (`Player`) is a `pysidtracker.playspec.SpecPlayer` running
`specs/goattracker.play`, a playspec of the packed playroutine (`player.s` /
`altplayer.s`, V2.34–V2.76, mono and stereo): sequencer (transpose/repeat/restart),
funktempo, wave/pulse/filter table execution including wavetable commands,
speedtable vibrato/portamento (including calculated speeds), gateoff timer and
hard restart, with every greloc define a layout flag. `songimage.song_image` packs
the song as greloc packs it (instruments in hard-restart/no-hard-restart/legato
order, packed patterns and orderlists, 1-based tables) behind a stub jump table,
so the spec's layout is known by construction; the `Build` options become the
defines (`adparam`, the pulse/realtime skips, SIMPLEPULSE, NOEFFECTS for
`live_vibrato`, DEFAULTTEMPO, the binary relocator's `vibstop`/`vibinit`/
`nohr_wave`/`pulse_step`), `idle` the channels the schedule runs, a `state` the
variables and ghost the first call starts from, `calls` the `mt_play` calls a
frame's stub makes, and `voices`/`overlay` where each channel's register stores
land. The packed player never stops: a song plays on for as long as it is called.
Its render is validated byte-exactly against a `sidplayfp` oracle, and the spec run
in place on real tunes against their own 6502 ([oracle-testing.md](oracle-testing.md)).

`play_frame()` returns one PAL frame's changed register writes in ascending
register order (the first frame returns all 25 registers, since the base
`MemPlayer` diff has no prior snapshot); `render_grid(nframes)` returns the
forward-filled 25-register per-frame grid of `$D400`; a stereo build's other chip
is written at its own address. Not implemented: the editor's jamming / mid-song
start modes.

Register logs are one `clock reg val` triple per line (absolute clock in PAL CPU
cycles, decimal, `#` comments). `write_reglog` / `read_reglog` write and read
them; `iter_register_writes` yields the writes. Rendering drives
[pylibresidfp](https://pypi.org/project/pylibresidfp/) (libresidfp emulation),
placing each register write at the same in-frame offset the register log uses;
`render_samples` returns raw 16-bit samples and accepts a `device=` for any
other emulator object with `run(writes, until)` and `sampling_hz`.

## References

- GoatTracker 2.76 format documentation and `player.s`
  ([GoatTracker 2](https://sourceforge.net/projects/goattracker2/)).
- [NinjaTracker 2](http://covertbitops.c64.org).
- [pylibresidfp](https://pypi.org/project/pylibresidfp/) — libresidfp SID emulation.
- [`pysidtracker`](https://github.com/anarkiwi/pysidtracker) — shared
  container/image/detection base.
