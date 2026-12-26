"""A program's title becomes a name: trimmed, bounded and safe to show."""

from __future__ import annotations

import pytest

from punt_lux.pty.local_host import LocalHost
from punt_lux.pty.program_title import ProgramTitle

_HOST = LocalHost("Pembroke.example.net")

# The first and last code point of each status glyph range.
_GLYPHS = (
    0x002A,
    0x00B7,
    0x2022,
    0x200D,
    0x23E9,
    0x23FA,
    0x25A0,
    0x25FF,
    0x2600,
    0x27BF,
    0x2800,
    0x28FF,
    0x2B00,
    0x2BFF,
    0xFE0F,
    0x1F300,
    0x1FAFF,
)
# Printable neighbours just outside those ranges.
_NEIGHBOURS = (
    0x0029,
    0x002B,
    0x00B6,
    0x00B8,
    0x2021,
    0x2023,
    0x23E8,
    0x23FB,
    0x259F,
    0x27C0,
    0x27FF,
    0x2900,
    0x2AFF,
    0x2C00,
    0x1F265,  # the last assigned character below U+1F300
    0x1FB00,
)


def _label(title: str) -> str:
    return ProgramTitle(title).label(_HOST)


@pytest.mark.parametrize("glyph", _GLYPHS)
def test_a_status_glyph_is_trimmed_from_either_end(glyph: int) -> None:
    assert _label(f"{chr(glyph)} fix tests {chr(glyph)}") == "fix tests"


@pytest.mark.parametrize("neighbour", _NEIGHBOURS)
def test_the_neighbours_of_a_glyph_range_are_kept(neighbour: int) -> None:
    assert _label(f"{chr(neighbour)} fix") == f"{chr(neighbour)} fix"


@pytest.mark.parametrize(
    ("title", "label"),
    [
        ("\u2733 fix tests", "fix tests"),
        ("\u2733\ufe0f \u2022 fix tests", "fix tests"),
        ("*scratch*", "*scratch*"),
        ("build *", "build"),
        ("  too    many   spaces ", "too many spaces"),
        ("OC | lux-oc", "OC | lux-oc"),
        ("\u2733 \u25cf", ""),
        ("\u2733", ""),
        ("", ""),
    ],
)
def test_glyphs_and_spaces_are_trimmed(title: str, label: str) -> None:
    assert _label(title) == label


@pytest.mark.parametrize(
    "title",
    ["a\x1b[31mb", "a\x00b", "a\x9bb", "a\u202eb", "a\ud800b", "a\x07b"],
)
def test_control_and_format_characters_are_removed(title: str) -> None:
    label = _label(title)
    assert label.startswith("a")
    assert label.isprintable()


def test_a_long_title_is_cut_to_the_label_limit() -> None:
    assert _label("x" * 5000) == "x" * 64


@pytest.mark.parametrize(
    ("title", "label"),
    [
        ("jim@okinos: ~/dir", "okinos"),
        ("jim@okinos:~", "okinos"),
        ("root@web-1.example.com: /var/log", "web-1.example.com"),
        ("mail bob@example.com: today", "mail bob@example.com: today"),
        ("bob@example.com: re your patch", "bob@example.com: re your patch"),
    ],
)
def test_a_remote_prompt_title_gives_the_host(title: str, label: str) -> None:
    assert _label(title) == label


@pytest.mark.parametrize(
    ("title", "label"),
    [
        ("Pembroke.example.net :: lux", "lux"),
        ("pembroke :: lux", "lux"),
        ("PEMBROKE::lux", "lux"),
        ("okinos :: lux", "okinos: lux"),
        ("pembroke-2 :: lux", "pembroke-2: lux"),
    ],
)
def test_this_hosts_name_is_removed_from_a_tmux_title(title: str, label: str) -> None:
    assert _label(title) == label


@pytest.mark.parametrize(
    ("title", "label"),
    [
        ("prod-db :: Terminal :: root", "prod-db: Terminal: root"),
        ("prod-db::root", "prod-db: root"),
        ("prod-db:\u200d:root", "prod-db: root"),
        ("prod-db:\ufe0f:root", "prod-db: root"),
        ("prod-db ::: root", "prod-db: root"),
        ("pembroke :: prod-db :: root", "prod-db: root"),
    ],
)
def test_a_title_cannot_pose_as_a_frame_name(title: str, label: str) -> None:
    assert _label(title) == label
