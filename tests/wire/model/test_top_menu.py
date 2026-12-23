"""TopMenu: which top-level menu an identity is listed under, and the bar order."""

from __future__ import annotations

import pytest

from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.menu_models import Menu, MenuAction
from punt_lux.wire.model.top_menu import TopMenu, TopMenuListing


@pytest.mark.parametrize(
    ("identity", "expected"),
    [
        (ClientIdentity(kind="mcp-session", name="c", repo="/w/lux"), TopMenu.PROJECTS),
        (ClientIdentity(kind="cli", name="lux-cli", repo="/w/lux"), TopMenu.PROJECTS),
        (ClientIdentity(kind="app", name="voxd"), TopMenu.SERVICES),
        (ClientIdentity(kind="cli", name="lux-cli"), TopMenu.SERVICES),
        (ClientIdentity.terminal_daemon(lease_ttl=30), TopMenu.SERVICES),
    ],
)
def test_an_identity_is_listed_under_one_menu(
    identity: ClientIdentity, expected: TopMenu
) -> None:
    assert TopMenu.of(identity) is expected


def test_an_app_that_merely_resembles_the_daemon_is_a_service() -> None:
    assert TopMenu.of(ClientIdentity(kind="cli", name="luxd-pty")) is TopMenu.SERVICES


def test_the_menus_are_in_bar_order() -> None:
    assert [menu.label for menu in TopMenu] == ["Projects", "Services"]


def test_rank_follows_the_bar_and_puts_an_unknown_menu_last() -> None:
    ranks = [TopMenu.rank(label) for label in ("Projects", "Services")]

    assert ranks == [0, 1]
    assert TopMenu.rank("Elsewhere") == 2


def _in_services(name: str) -> TopMenuListing:
    return TopMenuListing(
        TopMenu.SERVICES, Menu(label=name, items=[MenuAction(id=name, label="Go")])
    )


def test_a_menu_with_no_listings_is_none() -> None:
    assert TopMenu.SERVICES.menu_of([]) is None


def test_a_nesting_menu_holds_each_listing_as_a_submenu() -> None:
    menu = TopMenu.PROJECTS.menu_of([_in_services("lux")])

    assert menu is not None
    assert (menu.label, [type(i) for i in menu.items]) == ("Projects", [Menu])


def test_services_holds_each_listing_under_its_host() -> None:
    listing = TopMenuListing(
        TopMenu.SERVICES,
        Menu(label="Vox Player", items=[MenuAction(id="m", label="Go")], host="mac"),
    )

    menu = TopMenu.SERVICES.menu_of([listing])

    assert menu is not None
    (host,) = menu.items
    assert isinstance(host, Menu)
    assert (host.label, [getattr(i, "label", "") for i in host.items]) == (
        "mac",
        ["Vox Player"],
    )


def test_two_hosts_are_two_submenus_in_host_order() -> None:
    def on(host: str, name: str) -> TopMenuListing:
        return TopMenuListing(TopMenu.SERVICES, Menu(label=name, items=[], host=host))

    menu = TopMenu.SERVICES.menu_of([on("mac", "a"), on("linux", "b"), on("mac", "c")])

    assert menu is not None
    assert [
        (h.label, [getattr(i, "label", "") for i in h.items])
        for h in menu.items
        if isinstance(h, Menu)
    ] == [("linux", ["b"]), ("mac", ["a", "c"])]


def test_menus_over_groups_by_menu_in_bar_order_and_sorts_by_label() -> None:
    menus = TopMenu.menus_over(
        [
            _in_services("vox"),
            TopMenuListing(TopMenu.PROJECTS, Menu(label="b", items=[])),
            TopMenuListing(TopMenu.PROJECTS, Menu(label="a", items=[])),
        ]
    )

    assert [(m.label, [getattr(i, "label", "") for i in m.items]) for m in menus] == [
        ("Projects", ["a", "b"]),
        ("Services", [getattr(menus[1].items[0], "label", "")]),
    ]


def test_a_declared_friendly_name_is_what_services_lists() -> None:
    identity = ClientIdentity(kind="app", name="voxd", friendly="Vox Player")

    assert identity.listed_as("voxd") == "Vox Player"


def test_without_a_friendly_name_the_daemon_keeps_the_name_it_is_given() -> None:
    assert ClientIdentity(kind="app", name="voxd").listed_as("voxd") == "voxd"


def test_the_terminal_daemon_declares_terminals() -> None:
    identity = ClientIdentity.terminal_daemon(lease_ttl=30)

    assert identity.listed_as(identity.name) == "Terminals"
