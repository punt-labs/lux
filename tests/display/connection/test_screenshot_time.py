"""A large photo screen is encoded well inside the time a caller waits."""

from __future__ import annotations

import time

import numpy as np
import pytest

from punt_lux.display.connection.raw_frame import RawFrame

# One 4K photo screen: seconds allowed, far below the 5 s the Hub waits.
_BUDGET = 3.5


def _photo(width: int, height: int) -> RawFrame:
    """Return gradients with sensor-like grain, which compresses as a photo does."""
    y, x = np.mgrid[0:height, 0:width]
    grain = np.random.default_rng(0).integers(0, 6, (height, width, 4))
    bands = np.stack((x // 16, y // 9, (x + y) // 24, np.full_like(x, 255)), axis=2)
    return RawFrame(width, height, (bands + grain).astype(np.uint8).tobytes())


@pytest.mark.slow
def test_a_4k_photo_screen_is_encoded_in_time() -> None:
    frame = _photo(3840, 2160)

    started = time.perf_counter()
    shot = frame.screenshot()
    elapsed = time.perf_counter() - started

    print(f"4K encode {elapsed:.2f} s, {len(shot.png)} chars, {shot.caption}")
    assert elapsed < _BUDGET
