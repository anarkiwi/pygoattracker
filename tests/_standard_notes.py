"""A tune's own code played from a note table holding the standard words."""

from pysidtracker.irqhost import TunePlayer
from pysidtracker.notes import frequency
from pysidtracker.testing import song_frames

CLOCK = 985248


def standard_table(raw: bytes, base: int, low: int, high: int) -> bytes:
    """``raw`` with the note tables at addresses ``low`` and ``high`` set to the
    standard words; ``base`` is the file offset of address zero."""
    out = bytearray(raw)
    for note in range(abs(high - low)):
        word = frequency(note, CLOCK)
        out[base + low + note] = word & 0xFF
        out[base + high + note] = word >> 8
    return bytes(out)


def assert_standard_notes_equal_the_6502(fmt, raw: bytes, song: int, tables):
    """The tune's own code run on a copy whose note table holds the standard words
    plays what the format's spec player does read from the standard words.
    ``tables(raw, model)`` gives ``standard_table``'s base, low and high."""
    model = fmt.load(raw, song - 1)
    frames = song_frames(raw, song)
    standard = fmt.spec_player(model, notes=CLOCK).render_grid(frames)
    patched = standard_table(raw, *tables(raw, model))
    assert standard == TunePlayer(patched, song - 1).render_grid(frames)
