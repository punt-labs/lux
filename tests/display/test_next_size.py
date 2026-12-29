"""The size foretold for a window follows the content, a user's size, or both."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from punt_lux.display.next_size import NextSize

_ALWAYS = 64
_HELD = (300.0, 200.0)


def _measure(
    fitted: tuple[float, float],
    *,
    flags: int = 0,
    fit_frames: tuple[int, int] = (0, 0),
    only_grows: bool = False,
) -> tuple[float, float]:
    """Foretell the next size of a window held at ``_HELD``."""

    def content_size(_window: object) -> SimpleNamespace:
        return SimpleNamespace(x=fitted[0], y=fitted[1])

    imgui = SimpleNamespace(
        WindowFlags_=SimpleNamespace(always_auto_resize=SimpleNamespace(value=_ALWAYS)),
        internal=SimpleNamespace(calc_window_next_auto_fit_size=content_size),
    )
    window = SimpleNamespace(
        size_full=SimpleNamespace(x=_HELD[0], y=_HELD[1]),
        flags=flags,
        auto_fit_frames_x=fit_frames[0],
        auto_fit_frames_y=fit_frames[1],
        auto_fit_only_grows=only_grows,
    )
    return NextSize(imgui, window).measure()


def test_a_window_the_user_sized_keeps_its_size() -> None:
    assert _measure((500.0, 90.0)) == _HELD


def test_a_window_that_always_fits_takes_its_contents_size() -> None:
    assert _measure((500.0, 90.0), flags=_ALWAYS) == (500.0, 90.0)


@pytest.mark.parametrize(
    ("fit_frames", "expected"),
    [((1, 0), (500.0, 200.0)), ((0, 1), (300.0, 90.0)), ((2, 2), (500.0, 90.0))],
    ids=["width", "height", "both"],
)
def test_only_the_side_still_fitting_follows_the_content(
    fit_frames: tuple[int, int], expected: tuple[float, float]
) -> None:
    assert _measure((500.0, 90.0), fit_frames=fit_frames) == expected


def test_a_window_that_only_grows_never_shrinks_to_its_content() -> None:
    size = _measure((500.0, 90.0), fit_frames=(1, 1), only_grows=True)
    assert size == (500.0, 200.0)
