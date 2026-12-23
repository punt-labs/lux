"""Each client is listed under the top-level menu its identity earns (DES-133)."""

from __future__ import annotations

from punt_lux.hub.client_session import ClientSession
from punt_lux.kernel.local_host import LocalHost
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.menu_models import Menu, MenuAction
from punt_lux.wire.model.session_callback import SessionCallback
from tests.hub.test_callback_menu import (
    _alerts,
    _labels_under,
    _menus,
    _session,
    _SilentLeg as _Leg,
    _submenu,
    _top_menu,
)

HOST = LocalHost.name()


def _terminal_daemon() -> ClientSession:
    """The session luxd-pty holds: its identity, a leg, and "New terminal"."""
    return (
        ClientSession(0.0)
        .with_identity(ClientIdentity.terminal_daemon(lease_ttl=30))
        .attached(_Leg())
        .with_callback(SessionCallback(id="terminal", label="New terminal"))
    )


def _voxd() -> ClientSession:
    return _session(
        "voxd", None, SessionCallback(id="music", label="Music"), kind="app"
    )


def _friendly_daemon(friendly: str) -> ClientSession:
    """A repository-less daemon that declares the name it is listed under."""
    return (
        ClientSession(0.0)
        .with_identity(ClientIdentity(kind="app", name="voxd", friendly=friendly))
        .attached(_Leg())
        .with_callback(SessionCallback(id="music", label="Music"))
    )


def _host_menu(menus: list[Menu]) -> Menu:
    """Return the one host submenu under Services."""
    return _submenu(menus, HOST, "Services")


class TestWhichMenuAClientIsUnder:
    def test_a_repository_is_a_project(self) -> None:
        menus = _menus(("lux", _session("claude", "/w/lux", _alerts())))

        assert [menu.label for menu in menus] == ["Projects"]

    def test_a_service_is_never_listed_under_projects(self) -> None:
        menus = _menus(
            ("vox", _voxd()), ("lux", _session("claude", "/w/lux", _alerts()))
        )

        assert _labels_under(_top_menu(menus, "Projects")) == ["lux"]
        assert _labels_under(_top_menu(menus, "Services")) == [HOST]

    def test_a_service_path_is_services_then_its_host_then_its_name(self) -> None:
        menus = _menus(("vox", _voxd()))

        assert _labels_under(_host_menu(menus)) == ["voxd"]
        assert _labels_under(_submenu([_host_menu(menus)], "voxd", HOST)) == ["Music"]

    def test_the_terminal_daemon_is_a_service(self) -> None:
        menus = _menus(("pty", _terminal_daemon()))

        assert [menu.label for menu in menus] == ["Services"]

    def test_the_terminal_daemon_is_listed_as_terminals_under_its_host(self) -> None:
        menus = _menus(("pty", _terminal_daemon()))

        assert _labels_under(_host_menu(menus)) == ["Terminals"]

    def test_new_terminal_sits_at_services_host_terminals(self) -> None:
        menus = _menus(("pty", _terminal_daemon()))

        terminals = _submenu([_host_menu(menus)], "Terminals", HOST)
        assert [type(item) for item in terminals.items] == [MenuAction]
        assert _labels_under(terminals) == ["New terminal"]


class TestTheFriendlyName:
    def test_a_daemon_that_declares_a_name_is_listed_under_it(self) -> None:
        menus = _menus(("vox", _friendly_daemon("Vox Player")))

        assert _labels_under(_host_menu(menus)) == ["Vox Player"]

    def test_a_daemon_that_declares_none_keeps_its_program_name(self) -> None:
        menus = _menus(("vox", _voxd()))

        assert _labels_under(_host_menu(menus)) == ["voxd"]

    def test_the_host_level_is_present_with_one_host_connected(self) -> None:
        menus = _menus(("vox", _voxd()), ("pty", _terminal_daemon()))

        assert _labels_under(_top_menu(menus, "Services")) == [HOST]
        assert _labels_under(_host_menu(menus)) == ["Terminals", "voxd"]


class TestTheBarOrder:
    def test_projects_then_services(self) -> None:
        menus = _menus(
            ("vox", _voxd()),
            ("pty", _terminal_daemon()),
            ("lux", _session("claude", "/w/lux", _alerts())),
        )

        assert [menu.label for menu in menus] == ["Projects", "Services"]

    def test_a_menu_nobody_is_listed_under_is_not_sent(self) -> None:
        menus = _menus(("vox", _voxd()), ("pty", _terminal_daemon()))

        assert [menu.label for menu in menus] == ["Services"]
