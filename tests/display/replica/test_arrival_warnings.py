"""ArrivalWarnings: warn only for a title that more submenus share than projects."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from punt_lux.display.replica.arrival_warnings import ArrivalWarnings
from punt_lux.wire.model.identity import HubId
from tests.menu_doubles import checked_menu, wire_menu

if TYPE_CHECKING:
    import pytest

    from punt_lux.display.menus.wire import WireMenu


def _top(*subs: dict[str, object]) -> WireMenu:
    return checked_menu(wire_menu("Projects", list(subs)))


def _sub(title: str, host: str, project: str | None) -> dict[str, object]:
    return wire_menu(
        title, [], host=host, project=project, base=title if project else None
    )


def _shared(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        r.getMessage() for r in caplog.records if "share one title" in r.getMessage()
    ]


def test_a_title_on_two_machines_is_not_a_shared_title(
    caplog: pytest.LogCaptureFixture,
) -> None:
    mac = _sub("lux", "mac", "checkout\x1fmac\x1f/w/lux")
    pc = _sub("lux", "pc", "checkout\x1fpc\x1f/w/lux")

    with caplog.at_level(logging.WARNING):
        ArrivalWarnings().arrived(HubId("h", 1), [_top(mac, pc)])

    assert _shared(caplog) == []


def test_distinct_projects_on_one_machine_are_not_a_shared_title_beside_a_dup(
    caplog: pytest.LogCaptureFixture,
) -> None:
    a = _sub("lux", "mac", "checkout\x1fmac\x1f/a/lux")
    b = _sub("lux", "mac", "checkout\x1fmac\x1f/b/lux")
    pc = _sub("vox", "pc", None)
    pc_again = _sub("vox", "pc", None)

    with caplog.at_level(logging.WARNING):
        ArrivalWarnings().arrived(HubId("h", 1), [_top(a, b, pc, pc_again)])

    assert len(_shared(caplog)) == 1


def test_a_host_submenu_is_titled_by_its_machine_and_needs_no_host(
    caplog: pytest.LogCaptureFixture,
) -> None:
    host = wire_menu("mac", [], project="host\x1fmac", base="mac")

    with caplog.at_level(logging.WARNING):
        ArrivalWarnings().arrived(
            HubId("h", 1), [checked_menu(wire_menu("Services", [host]))]
        )

    assert caplog.records == []


def _services(*daemons: dict[str, object]) -> WireMenu:
    host = wire_menu("mac", list(daemons), project="host\x1fmac", base="mac")
    return checked_menu(wire_menu("Services", [host]))


def test_a_services_daemon_that_names_no_host_is_warned_about(
    caplog: pytest.LogCaptureFixture,
) -> None:
    daemon = wire_menu("Terminals", [], host="")

    with caplog.at_level(logging.WARNING):
        ArrivalWarnings().arrived(HubId("h", 1), [_services(daemon)])

    assert "without a host" in caplog.text


def test_two_daemons_under_one_host_sharing_a_title_are_warned_about(
    caplog: pytest.LogCaptureFixture,
) -> None:
    first = wire_menu("Terminals", [], host="mac")
    second = wire_menu("Terminals", [], host="mac")

    with caplog.at_level(logging.WARNING):
        ArrivalWarnings().arrived(HubId("h", 1), [_services(first, second)])

    assert len(_shared(caplog)) == 1


def test_a_daemon_that_names_its_host_is_not_warned_about(
    caplog: pytest.LogCaptureFixture,
) -> None:
    daemon = wire_menu("Terminals", [], host="mac")

    with caplog.at_level(logging.WARNING):
        ArrivalWarnings().arrived(HubId("h", 1), [_services(daemon)])

    assert caplog.records == []
