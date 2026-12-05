"""MenuName: the shared rules for every name a terminal menu shows."""

from __future__ import annotations

import pytest

from punt_lux.wire.stream.control_fields import ControlError
from punt_lux.wire.stream.launcher_name import LauncherName
from punt_lux.wire.stream.menu_name import MenuName
from punt_lux.wire.stream.session_label import SessionLabel


@pytest.mark.parametrize(
    "text",
    [
        "",
        "work",
        "Büro ☕",
        "x" * 64,
        "\u2699\ufe0f build",  # an emoji and its variation selector
        "a\u3164b",  # a blank character beside a visible one
    ],
)
def test_menu_name_accepts(text: str) -> None:
    assert MenuName(text, "name").text == text


@pytest.mark.parametrize(
    "text",
    [
        "x" * 65,
        "a\nb",
        "a\x00",
        "\x9b2J",
        "\x7f",
        "\ud800",
        "a\u202eb",  # right-to-left override (Cf)
        "a\u2066b",  # directional isolate (Cf)
        "a\u200bb",  # zero-width space (Cf)
        "a\u2028b",  # line separator (Zl)
        "a\u2029b",  # paragraph separator (Zp)
        "a\ue000b",  # private use (Co)
        "a\u0378b",  # unassigned (Cn)
    ],
)
def test_menu_name_refuses(text: str) -> None:
    with pytest.raises(ControlError, match="name"):
        MenuName(text, "name")


@pytest.mark.parametrize(
    ("kind", "field"), [(SessionLabel, "label"), (LauncherName, "launcher")]
)
def test_each_kind_names_its_own_field_in_a_refusal(
    kind: type[SessionLabel | LauncherName], field: str
) -> None:
    with pytest.raises(ControlError, match=f"^{field} "):
        kind("x" * 65)


@pytest.mark.parametrize(
    "text",
    [
        "\u3164",  # Hangul filler
        "\u2800",  # braille blank
        "\u115f\u1160",  # Hangul fillers
        "\u3000\u3000",  # two ideographic spaces
        "\u00a0",  # no-break space
        " ",
        "\u3164\ufe0f",  # nothing in it draws
    ],
)
def test_menu_name_refuses_a_name_that_draws_blank(text: str) -> None:
    with pytest.raises(ControlError, match="name"):
        MenuName(text, "name")


def test_an_empty_name_is_still_allowed() -> None:
    assert MenuName("", "name").text == ""
