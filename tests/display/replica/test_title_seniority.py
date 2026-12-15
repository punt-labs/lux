"""TitleSeniority: the oldest project keeps a plain title, whatever its text does."""

from __future__ import annotations

from punt_lux.display.menus.project_ref import ProjectGroup
from punt_lux.display.replica.title_seniority import TitleSeniority

_A: ProjectGroup = (None, "mac", "a")
_B: ProjectGroup = (None, "", "b")
_C: ProjectGroup = (None, "pc", "c")


def test_the_older_project_keeps_the_plain_title() -> None:
    order = TitleSeniority()
    order.listed({_A: "lux", _B: "lux"})

    assert order.distinct({_A: "lux", _B: "lux"}) == {_A: "lux", _B: "lux (2)"}


def test_a_changed_text_does_not_change_who_is_older() -> None:
    order = TitleSeniority()
    order.listed({_A: "lux", _B: "lux"})
    order.listed({_A: "mac :: lux", _B: "lux", _C: "pc :: vox"})
    order.listed({_A: "lux", _B: "lux"})

    assert order.distinct({_A: "lux", _B: "lux"}) == {_A: "lux", _B: "lux (2)"}


def test_a_number_never_lands_on_a_title_an_older_project_holds() -> None:
    order = TitleSeniority()
    order.listed({_A: "lux (2)", _B: "lux", _C: "lux"})

    titles = order.distinct({_A: "lux (2)", _B: "lux", _C: "lux"})

    assert titles == {_A: "lux (2)", _B: "lux", _C: "lux (3)"}


def test_a_departed_project_hands_its_place_to_the_next() -> None:
    order = TitleSeniority()
    order.listed({_A: "lux", _B: "lux"})
    order.listed({_B: "lux"})

    assert order.distinct({_B: "lux"}) == {_B: "lux"}
