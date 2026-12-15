"""TitleSeniority: the older project keeps its text; a number given is held."""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.display.menus.project_ref import ProjectGroup
from punt_lux.display.replica.title_seniority import TitleSeniority

if TYPE_CHECKING:
    from collections.abc import Callable

_A: ProjectGroup = (None, "mac", "a")
_B: ProjectGroup = (None, "", "b")
_C: ProjectGroup = (None, "pc", "c")


def _plain(_key: ProjectGroup) -> str:
    return ""


def _named(key: ProjectGroup) -> str:
    return f"{key[1]} :: " if key[1] else ""


def _bases(asked: dict[ProjectGroup, str]) -> dict[ProjectGroup, str]:
    return {key: text.partition(" (")[0] for key, text in asked.items()}


def _titled(
    seniority: TitleSeniority,
    asked: dict[ProjectGroup, str],
    lead: Callable[[ProjectGroup], str] = _plain,
) -> dict[ProjectGroup, str]:
    return seniority.titled(asked, _bases(asked), lead)


def test_the_older_project_keeps_the_plain_title() -> None:
    titles = _titled(TitleSeniority(), {_A: "lux", _B: "lux"})

    assert titles == {_A: "lux", _B: "lux (2)"}


def test_a_held_number_survives_a_lead_appearing_and_going() -> None:
    seniority = TitleSeniority()
    asked = {_A: "lux", _B: "lux"}
    _titled(seniority, asked)
    _titled(seniority, {**asked, _C: "vox"}, _named)

    assert _titled(seniority, asked) == {_A: "lux", _B: "lux (2)"}


def test_a_number_given_while_collided_is_held_once_the_collision_is_gone() -> None:
    seniority = TitleSeniority()
    asked = {_A: "lux", _B: "lux"}
    _titled(seniority, asked)

    assert _titled(seniority, asked, _named) == {_A: "mac :: lux", _B: "lux (2)"}


def test_a_number_never_lands_on_a_title_an_older_project_holds() -> None:
    asked = {_A: "lux (2)", _B: "lux", _C: "lux"}

    titles = TitleSeniority().titled(asked, {_A: "lux", _B: "lux", _C: "lux"}, _plain)

    assert titles == {_A: "lux (2)", _B: "lux", _C: "lux (3)"}


def test_a_younger_project_that_now_collides_is_numbered() -> None:
    seniority = TitleSeniority()
    _titled(seniority, {_A: "lux", _B: "lux", _C: "vox"}, _named)

    titles = _titled(seniority, {_A: "lux", _B: "lux", _C: "vox"}, _plain)

    assert titles == {_A: "lux", _B: "lux (2)", _C: "vox"}


def test_a_number_is_held_when_the_older_project_departs() -> None:
    seniority = TitleSeniority()
    _titled(seniority, {_A: "lux", _B: "lux"})

    assert _titled(seniority, {_B: "lux"}) == {_B: "lux (2)"}
