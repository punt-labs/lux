"""ProjectRef: which project a Projects submenu is, and who may merge it."""

from __future__ import annotations

from punt_lux.display.menus.project_ref import NO_PROJECT, ProjectRef
from punt_lux.wire.model.identity import HubId

_ONE = HubId("h", 1)
_TWO = HubId("h", 2)


def test_a_checkout_is_the_same_project_through_any_hub() -> None:
    ref = ProjectRef("checkout\x1fmac\x1f/w/lux", "lux")

    assert ref.group(_ONE, "mac", "lux") == ref.group(_TWO, "mac", "lux")


def test_a_headless_session_key_belongs_to_its_hub() -> None:
    ref = ProjectRef("session\x1fclient\x1fa", "voxd")

    assert ref.group(_ONE, "mac", "voxd") != ref.group(_TWO, "mac", "voxd")


def test_a_hub_that_declared_nothing_is_read_by_its_title() -> None:
    assert NO_PROJECT.group(_ONE, "mac", "lux") == (_ONE, "mac", "lux")


def test_the_base_is_the_title_when_none_was_declared() -> None:
    assert NO_PROJECT.base_or("lux (2)") == "lux (2)"


def test_a_declared_base_wins_over_the_numbered_title() -> None:
    assert ProjectRef("x", "lux").base_or("lux (2)") == "lux"
