"""With two Displays, a session wears the theme of the one last typing in it."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

pytest.importorskip("pyghostty")

from tests.pty.theme_rig import (
    BLACK,
    DARK_NOTICE,
    LIGHT_NOTICE,
    TELL_ME,
    WHITE,
    ThemeRig,
)


@pytest.fixture
def rig() -> Iterator[ThemeRig]:
    built = ThemeRig()
    yield built
    built.close()


def test_attaching_changes_nothing(rig: ThemeRig) -> None:
    dark, light = rig.display(), rig.display()
    rig.declare(dark, "dark")
    process = rig.program(TELL_ME)
    rig.declare(light, "light")
    rig.attach(light, 0)
    assert process.written == []
    assert rig.asked_background(process) == BLACK


def test_input_from_each_display_switches_the_session(rig: ThemeRig) -> None:
    dark, light = rig.display(), rig.display()
    rig.declare(dark, "dark")
    rig.declare(light, "light")
    process = rig.program(TELL_ME)
    first, second = rig.attach(dark, 0), rig.attach(light, 0)
    rig.types(light, second, b"a")
    rig.types(dark, first, b"b")
    assert process.written == [LIGHT_NOTICE, b"a", DARK_NOTICE, b"b"]


def test_a_session_started_after_input_takes_the_typists_theme(
    rig: ThemeRig,
) -> None:
    dark, light = rig.display(), rig.display()
    rig.declare(dark, "dark")
    rig.declare(light, "light")
    rig.program()
    rig.types(light, rig.attach(light, 0), b"a")
    assert rig.asked_background(rig.program()) == WHITE


def test_a_choice_reaches_what_it_views_and_what_nobody_views(
    rig: ThemeRig,
) -> None:
    mine, theirs = rig.display(), rig.display()
    rig.declare(mine, "dark")
    rig.declare(theirs, "dark")
    viewed, other, unviewed = (rig.program(TELL_ME) for _ in range(3))
    rig.attach(mine, 0)
    rig.attach(theirs, 1)
    rig.declare(mine, "light")
    assert [p.written for p in (viewed, other, unviewed)] == [
        [LIGHT_NOTICE],
        [],
        [LIGHT_NOTICE],
    ]
