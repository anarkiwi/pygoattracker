"""Generated inputs checked without the native player archive."""

import pytest

from pygoattracker import gensongs as gen
from pygoattracker import gt2defines

SWEEP = gen.sweep()


@pytest.mark.parametrize("size", gen.SIZES)
def test_songs_use_their_features(size):
    """Each sweep song uses exactly the features it was made with, read off its data."""
    for k, feats in enumerate(SWEEP):
        assert gt2defines.uses(gen.song(size, feats, 3, k)) == feats


def test_sweep_adds_one_feature_a_step():
    """The sweep starts plain and adds one feature (with what it needs) per step."""
    assert SWEEP[0] == () and set(SWEEP[-1]) == set(gt2defines.FEATURES)
    for a, b in zip(SWEEP, SWEEP[1:]):
        assert set(a) <= set(b) and len(set(b) - set(a)) <= 1


def test_stream_and_feature_dependencies():
    requested = gen.song("small", ("setpulseptr",), 4, 5)
    assert gt2defines.uses(requested) == ("pulse", "setpulseptr")
    assert requested == gen.song("small", ("pulse", "setpulseptr"), 4, 5)
    assert requested != gen.song("small", ("setpulseptr",), 4, 6)
    assert len(gen.song("small", (), 4, 5, full=True).instruments) == 4


def test_invalid_size():
    with pytest.raises(ValueError, match="unknown size"):
        gen.song("average", (), 0, 0)
