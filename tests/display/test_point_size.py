"""Text sizes are stated in points and drawn at the platform's pixels per inch."""

from __future__ import annotations

import platform

import pytest

from punt_lux.display.point_size import PointSize


@pytest.mark.parametrize(
    ("size", "system", "pixels"),
    [
        (PointSize.TERMINAL, "Darwin", 13.0),  # 13 pt at 72 per inch
        (PointSize.TERMINAL, "Linux", 16.0),  # 12 pt at 96 per inch
        (PointSize.INTERFACE, "Darwin", 13.0),  # 13 pt at 72 per inch
        (PointSize.INTERFACE, "Linux", 14.0),  # 10.5 pt at 96 per inch
    ],
)
def test_a_size_in_points_becomes_the_platforms_pixels(
    size: PointSize, system: str, pixels: float
) -> None:
    assert size.on(system) == pixels


@pytest.mark.parametrize(("system", "pixels"), [("Darwin", 10.5), ("Linux", 14.0)])
def test_any_points_become_the_platforms_pixels(
    system: str, pixels: float, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(platform, "system", lambda: system)

    assert PointSize.to_pixels(10.5) == pixels


def test_an_unknown_platform_is_sized_as_linux() -> None:
    assert PointSize.TERMINAL.on("FreeBSD") == PointSize.TERMINAL.on("Linux")


@pytest.mark.parametrize("size", PointSize)
def test_pixels_are_those_of_the_running_platform(size: PointSize) -> None:
    assert size.pixels == size.on(platform.system())
