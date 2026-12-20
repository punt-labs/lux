"""Each client is listed under the top-level menu its identity earns (DES-117)."""

from __future__ import annotations

from punt_lux.hub.client_session import ClientSession
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.menu_models import MenuAction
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


class TestWhichMenuAClientIsUnder:
    def test_a_repository_is_a_project(self) -> None:
        menus = _menus(("lux", _session("claude", "/w/lux", _alerts())))

        assert [menu.label for menu in menus] == ["Projects"]

    def test_a_service_is_never_listed_under_projects(self) -> None:
        menus = _menus(
            ("vox", _voxd()), ("lux", _session("claude", "/w/lux", _alerts()))
        )

        assert _labels_under(_top_menu(menus, "Projects")) == ["lux"]
        assert _labels_under(_top_menu(menus, "Services")) == ["voxd"]

    def test_a_service_path_is_services_then_its_name(self) -> None:
        menus = _menus(("vox", _voxd()))

        submenu = _submenu(menus, "voxd", "Services")
        assert _labels_under(submenu) == ["Music"]

    def test_the_terminal_daemon_is_not_a_project_or_a_service(self) -> None:
        menus = _menus(("pty", _terminal_daemon()))

        assert [menu.label for menu in menus] == ["Terminals"]

    def test_the_terminal_daemons_one_command_sits_directly_under_terminals(
        self,
    ) -> None:
        menus = _menus(("pty", _terminal_daemon()))

        items = _top_menu(menus, "Terminals").items
        assert [type(item) for item in items] == [MenuAction]
        assert _labels_under(_top_menu(menus, "Terminals")) == ["New terminal"]


class TestTheBarOrder:
    def test_projects_then_terminals_then_services(self) -> None:
        menus = _menus(
            ("vox", _voxd()),
            ("pty", _terminal_daemon()),
            ("lux", _session("claude", "/w/lux", _alerts())),
        )

        assert [menu.label for menu in menus] == ["Projects", "Terminals", "Services"]

    def test_a_menu_nobody_is_listed_under_is_not_sent(self) -> None:
        menus = _menus(("vox", _voxd()), ("pty", _terminal_daemon()))

        assert [menu.label for menu in menus] == ["Terminals", "Services"]
