"""ProjectBases: one base per project, the oldest Hub's, and a warning on dispute."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from punt_lux.display.menus.wire import WireMenu
from punt_lux.display.replica.project_bases import ProjectBases
from punt_lux.wire.model.identity import HubId
from tests.menu_doubles import checked_menu, wire_menu

if TYPE_CHECKING:
    import pytest

_CHECKOUT = "checkout\x1fmac\x1f/w/lux"


def _sub(base: str) -> WireMenu:
    return checked_menu(wire_menu("lux", [], host="mac", project=_CHECKOUT, base=base))


def test_the_oldest_hubs_base_is_kept() -> None:
    bases = ProjectBases()

    declared = bases.declared(
        [(HubId("h", 1), _sub("lux")), (HubId("h", 2), _sub("lucks"))]
    )

    assert [(p.host, p.base) for p in declared.values()] == [("mac", "lux")]


def test_a_dispute_is_warned_once_per_hub(caplog: pytest.LogCaptureFixture) -> None:
    bases = ProjectBases()
    nested = [(HubId("h", 1), _sub("lux")), (HubId("h", 2), _sub("lucks"))]

    with caplog.at_level(logging.WARNING):
        bases.declared(nested)
        bases.declared(nested)

    assert len(caplog.records) == 1


def test_a_departed_hub_is_warned_about_again_if_it_returns(
    caplog: pytest.LogCaptureFixture,
) -> None:
    bases = ProjectBases()
    nested = [(HubId("h", 1), _sub("lux")), (HubId("h", 2), _sub("lucks"))]

    with caplog.at_level(logging.WARNING):
        bases.declared(nested)
        bases.forget(HubId("h", 2))
        bases.declared(nested)

    assert len(caplog.records) == 2


def test_agreeing_hubs_are_not_warned(caplog: pytest.LogCaptureFixture) -> None:
    bases = ProjectBases()

    with caplog.at_level(logging.WARNING):
        bases.declared([(HubId("h", 1), _sub("lux")), (HubId("h", 2), _sub("lux"))])

    assert caplog.records == []


def test_the_warning_names_the_host_and_both_bases_never_the_checkout(
    caplog: pytest.LogCaptureFixture,
) -> None:
    bases = ProjectBases()

    with caplog.at_level(logging.WARNING):
        bases.declared([(HubId("h", 1), _sub("lux")), (HubId("h", 2), _sub("lucks"))])

    text = caplog.records[0].getMessage()
    assert ("mac" in text, "lux" in text, "lucks" in text, "/w/lux" in text) == (
        True,
        True,
        True,
        False,
    )


def test_every_base_sent_for_a_project_is_known() -> None:
    bases = ProjectBases()

    (project,) = bases.declared(
        [(HubId("h", 1), _sub("lux")), (HubId("h", 2), _sub("lucks"))]
    ).values()

    assert (project.is_sent("lux"), project.is_sent("lucks"), project.is_sent("x")) == (
        True,
        True,
        False,
    )
