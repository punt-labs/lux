"""The Display shows the top-level menus a Hub lists, in one bar order (DES-133)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.kernel.local_host import LocalHost
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.model.menu_models import Menu, MenuAction
from tests.display.replica.test_projects_tree import _bar, _item
from tests.hub.test_callback_menu import _alerts, _menus, _session
from tests.hub.test_top_menus import _terminal_daemon, _voxd
from tests.menu_doubles import make_menu_replica, wire_menu

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.display.replica.menu_replica import MenuReplica
    from punt_lux.wire.model.menu_models import MenuEntry


HOST = LocalHost.name()


def _hub_leaves(
    entries: list[MenuEntry], path: tuple[str, ...] = ()
) -> Iterator[tuple[tuple[str, ...], str]]:
    """Yield each command the Hub lists, with the menus it sits under."""
    for entry in entries:
        if isinstance(entry, Menu):
            yield from _hub_leaves(entry.items, (*path, entry.label))
        elif isinstance(entry, MenuAction):
            yield path, entry.label


def _display_leaves(manager: MenuReplica) -> list[tuple[tuple[str, ...], str]]:
    return [
        (tuple(row["path"]), row["label"])
        for row in manager.inventory_report()["menu_items"]
        if row["source"] == "session"
    ]


def _live_hub_menus() -> list[Menu]:
    return _menus(
        ("vox", _voxd()),
        ("pty", _terminal_daemon()),
        ("lux", _session("claude", "/w/lux", _alerts())),
    )


def _send_to_display(menus: list[Menu], hub: HubId) -> MenuReplica:
    manager = make_menu_replica()
    manager.replace_callback_menus([m.to_wire() for m in menus], hub=hub)
    return manager


def test_the_bar_reads_lux_projects_services_windows_help() -> None:
    manager = _send_to_display(_live_hub_menus(), HubId("h", 1))

    assert [s.label for s in manager.menu_model().sections] == [
        "Lux",
        "Projects",
        "Services",
        "Windows",
        "Help",
    ]


def test_the_display_lists_what_the_hub_lists() -> None:
    menus = _live_hub_menus()
    manager = _send_to_display(menus, HubId("h", 1))

    hub = sorted(_hub_leaves(list(menus)))
    assert sorted(_display_leaves(manager)) == hub


def test_a_services_command_is_under_services_then_its_service() -> None:
    manager = _send_to_display(_live_hub_menus(), HubId("h", 1))

    assert (("Services", HOST, "voxd"), "Music") in _display_leaves(manager)


def test_the_bar_draws_the_services_submenu() -> None:
    manager = _send_to_display(_live_hub_menus(), HubId("h", 1))

    assert _bar(manager).labels_under("Services") == (HOST,)
    assert _bar(manager).labels_under("Services", HOST) == ("Terminals", "voxd")
    assert _bar(manager).labels_under("Services", HOST, "voxd") == ("Music",)


def test_new_terminal_is_under_services_then_the_host_then_terminals() -> None:
    manager = _send_to_display(_live_hub_menus(), HubId("h", 1))

    assert _bar(manager).labels_under("Services", HOST, "Terminals") == (
        "New terminal",
    )


def test_hubs_that_send_different_menus_still_give_one_bar_order() -> None:
    manager = make_menu_replica()
    manager.replace_callback_menus(
        [wire_menu("Services", [wire_menu("voxd", [_item("Music")], host="mac")])],
        hub=HubId("a", 1),
    )
    manager.replace_callback_menus(
        [wire_menu("Projects", [wire_menu("lux", [_item("Notes")], host="mac")])],
        hub=HubId("b", 2),
    )

    labels = [s.label for s in manager.menu_model().sections]

    assert labels == ["Lux", "Projects", "Services", "Windows", "Help"]


def _terminal_hub(host: str, pid: int) -> tuple[HubId, list[dict[str, object]]]:
    """One machine's Hub, sending its terminal daemon under its host."""
    terminals = wire_menu("Terminals", [_item("New terminal")], host=host)
    services = wire_menu(
        "Services",
        [wire_menu(host, [terminals], project=f"host\x1f{host}", base=host)],
    )
    return HubId(host, pid), [services]


def test_two_machines_are_two_host_submenus_each_with_its_terminals() -> None:
    manager = make_menu_replica()
    for host, pid in (("mac", 1), ("pc", 2)):
        hub, menus = _terminal_hub(host, pid)
        manager.replace_callback_menus(menus, hub=hub)

    assert _bar(manager).labels_under("Services") == ("mac", "pc")
    assert _bar(manager).labels_under("Services", "pc", "Terminals") == (
        "New terminal",
    )


def test_two_hubs_on_one_machine_are_one_host_submenu() -> None:
    manager = make_menu_replica()
    for pid in (1, 2):
        _hub, menus = _terminal_hub("mac", pid)
        manager.replace_callback_menus(menus, hub=HubId("mac", pid))

    assert _bar(manager).labels_under("Services") == ("mac",)


def test_a_machine_leaving_removes_its_host_submenu() -> None:
    manager = make_menu_replica()
    for host, pid in (("mac", 1), ("pc", 2)):
        hub, menus = _terminal_hub(host, pid)
        manager.replace_callback_menus(menus, hub=hub)
    manager.forget_hub(HubId("pc", 2))

    assert _bar(manager).labels_under("Services") == ("mac",)
