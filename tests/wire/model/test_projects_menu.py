"""The Projects menu: one submenu per repository checkout, whatever the sessions.

DES-103 decision 2 amends DES-064 and DES-067: every connection that declares a
repository on one host shares one submenu, keyed by host and full path. Colliding
item labels are numbered; colliding submenu names (two checkouts) still are.
"""

from __future__ import annotations

from typing import final

from punt_lux.hub.callback_menu import CallbackMenu
from punt_lux.hub.client_roster import ClientRoster
from punt_lux.hub.client_session import ClientSession
from punt_lux.hub.named_sessions import NamedSessions
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.client_identity import ClientIdentity, ClientKind
from punt_lux.wire.model.menu_models import Menu, MenuAction
from punt_lux.wire.model.session_callback import SessionCallback


@final
class _SilentLeg:
    def wake(self) -> None:
        """Nothing to push; these tests read the bar."""


def _session(
    name: str,
    repo: str | None,
    *labels: str,
    kind: ClientKind = "mcp-session",
    host: str = "mac",
) -> ClientSession:
    session = (
        ClientSession(0.0)
        .with_identity(ClientIdentity(kind=kind, name=name, repo=repo, host=host))
        .attached(_SilentLeg())
    )
    for label in labels:
        session = session.with_callback(SessionCallback(id=label.lower(), label=label))
    return session


def _menus(*sessions: tuple[str, ClientSession]) -> list[Menu]:
    live = {ConnectionId(name): session for name, session in sessions}
    return CallbackMenu().read(NamedSessions.over(live, ClientRoster()))


def _top(menus: list[Menu], label: str) -> Menu:
    """Return the one top-level menu named *label*."""
    (top,) = [menu for menu in menus if menu.label == label]
    return top


def _submenus(menus: list[Menu], top: str = "Projects") -> dict[str, list[str]]:
    return {
        entry.label: [i.label for i in entry.items if isinstance(i, MenuAction)]
        for entry in _top(menus, top).items
        if isinstance(entry, Menu)
    }


def _titled(menus: list[Menu], top: str = "Projects") -> list[tuple[str, str | None]]:
    """Each submenu's title and the host it declares, in bar order."""
    return [(e.label, e.host) for e in _top(menus, top).items if isinstance(e, Menu)]


def _hosts(menus: list[Menu]) -> list[tuple[str, list[str]]]:
    """Each host submenu under Services, with the names listed under it."""
    return [
        (host.label, [e.label for e in host.items if isinstance(e, Menu)])
        for host in _top(menus, "Services").items
        if isinstance(host, Menu)
    ]


def test_the_top_level_menu_is_named_projects() -> None:
    menus = _menus(("a", _session("claude", "/w/lux", "Alerts")))

    assert [menu.label for menu in menus] == ["Projects"]


def test_two_sessions_in_one_repository_share_one_submenu() -> None:
    menus = _menus(
        ("a", _session("claude", "/w/lux", "Alerts")),
        ("b", _session("claude", "/w/lux", "Build")),
    )

    assert _submenus(menus) == {"lux": ["Alerts", "Build"]}


def test_two_sessions_with_the_same_item_label_number_the_items() -> None:
    menus = _menus(
        ("a", _session("claude", "/w/lux", "Alerts")),
        ("b", _session("claude", "/w/lux", "Alerts")),
    )

    assert _submenus(menus) == {"lux": ["Alerts", "Alerts (2)"]}


def test_two_checkouts_with_one_directory_name_stay_separate() -> None:
    menus = _menus(
        ("a", _session("claude", "/work/lux", "Alerts")),
        ("b", _session("claude", "/forks/lux", "Alerts")),
    )

    assert sorted(_submenus(menus)) == ["lux", "lux (2)"]


def test_one_path_on_two_machines_stays_separate() -> None:
    menus = _menus(
        ("a", _session("claude", "/w/lux", "Alerts", host="mac")),
        ("b", _session("claude", "/w/lux", "Alerts", host="pembroke")),
    )

    assert sorted(_titled(menus)) == [("lux", "mac"), ("lux", "pembroke")]


def test_a_program_with_no_repository_is_a_service_named_for_itself() -> None:
    menus = _menus(
        ("a", _session("claude", "/w/lux", "Alerts")),
        ("v", _session("voxd", None, "Music", kind="app")),
    )

    assert _submenus(menus) == {"lux": ["Alerts"]}
    assert _hosts(menus) == [("mac", ["voxd"])]


def test_items_sort_by_label_and_equal_labels_number_in_connection_order() -> None:
    menus = _menus(
        ("first", _session("claude", "/w/lux", "Build", "Alerts")),
        ("second", _session("claude", "/w/lux", "Alerts")),
    )
    (lux,) = _project_menus(menus)
    alerts = {i.label: i.id for i in lux.items if isinstance(i, MenuAction)}

    assert [i.label for i in lux.items if isinstance(i, MenuAction)] == [
        "Alerts",
        "Alerts (2)",
        "Build",
    ]
    assert "first" in alerts["Alerts"]
    assert "second" in alerts["Alerts (2)"]


def test_one_machine_leaves_the_host_out_of_the_label() -> None:
    menus = _menus(("a", _session("claude", "/w/lux", "Alerts", host="mac")))

    assert list(_submenus(menus)) == ["lux"]


def test_every_submenu_carries_the_host_its_clients_declared() -> None:
    menus = _menus(
        ("a", _session("claude", "/w/lux", "Alerts", host="okinos")),
        ("b", _session("claude", "/w/lux", "Alerts", host="pembroke")),
        ("v", _session("voxd", None, "Music", kind="app", host="okinos")),
    )

    assert sorted(_titled(menus)) == [("lux", "okinos"), ("lux", "pembroke")]
    assert _hosts(menus) == [("okinos", ["voxd"])]


def test_one_checkout_is_one_submenu_with_two_frame_labels() -> None:
    live = {
        ConnectionId("a"): _session("claude", "/w/lux", "Alerts"),
        ConnectionId("b"): _session("claude", "/w/lux", "Alerts"),
    }
    named = NamedSessions.over(live, ClientRoster())

    submenus = _submenus(CallbackMenu().read(named))
    scopes = [named.named(cid, "?") for cid in live]

    assert (list(submenus), [n.scope_label for n in scopes if n]) == (
        ["lux"],
        ["lux", "lux (2)"],
    )


def test_a_second_checkout_is_lux_2_whatever_the_session_count() -> None:
    menus = _menus(
        ("a", _session("claude", "/work/lux", "Alerts")),
        ("b", _session("claude", "/work/lux", "Build")),
        ("c", _session("claude", "/forks/lux", "Alerts")),
    )

    assert sorted(_submenus(menus)) == ["lux", "lux (2)"]


def test_the_senior_session_leaving_leaves_its_checkout_named_lux() -> None:
    live = {
        ConnectionId("a"): _session("claude", "/work/lux", "Alerts"),
        ConnectionId("b"): _session("claude", "/work/lux", "Build"),
        ConnectionId("c"): _session("claude", "/forks/lux", "Alerts"),
    }
    roster = ClientRoster()
    NamedSessions.over(live, roster)
    del live[ConnectionId("a")]

    menus = CallbackMenu().read(NamedSessions.over(live, roster))

    assert {t: [i.label for i in m] for t, m in _items(menus).items()} == {
        "lux": ["Build"],
        "lux (2)": ["Alerts"],
    }


def _items(menus: list[Menu]) -> dict[str, list[MenuAction]]:
    (projects,) = menus
    return {
        e.label: [i for i in e.items if isinstance(i, MenuAction)]
        for e in projects.items
        if isinstance(e, Menu)
    }


def test_a_registered_alerts_2_does_not_collide_with_a_numbered_duplicate() -> None:
    menus = _menus(
        ("a", _session("claude", "/w/lux", "Alerts", "Alerts (2)")),
        ("b", _session("claude", "/w/lux", "Alerts")),
    )

    assert _submenus(menus) == {"lux": ["Alerts", "Alerts (2)", "Alerts (3)"]}


def test_a_newer_sessions_alerts_stay_alerts_when_an_older_registers_later() -> None:
    menu = CallbackMenu()
    roster = ClientRoster()
    live = {ConnectionId("new"): _session("claude", "/w/lux", "Alerts")}
    menu.read(NamedSessions.over(live, roster))

    live = {
        ConnectionId("old"): _session("claude", "/w/lux", "Alerts"),
        **live,
    }
    read = menu.read(NamedSessions.over(live, roster))

    (projects,) = read
    (lux,) = [e for e in projects.items if isinstance(e, Menu)]
    held = {
        i.id.split("\x1f")[1]: i.label for i in lux.items if isinstance(i, MenuAction)
    }
    assert held == {"new": "Alerts", "old": "Alerts (2)"}


def test_the_first_session_leaving_does_not_swap_two_checkouts_on_the_bar() -> None:
    menu = CallbackMenu()
    roster = ClientRoster()
    live = {
        ConnectionId("a1"): _session("claude", "/x/lux", "Alerts"),
        ConnectionId("b"): _session("claude", "/y/lux", "Alerts"),
        ConnectionId("a2"): _session("claude", "/x/lux", "Build"),
    }
    menu.read(NamedSessions.over(live, roster))
    del live[ConnectionId("a1")]

    read = menu.read(NamedSessions.over(live, roster))

    assert _submenus(read) == {"lux": ["Build"], "lux (2)": ["Alerts"]}


def test_a_headless_app_on_two_machines_is_numbered_within_each() -> None:
    menus = _menus(
        ("a", _session("voxd", None, "Music", host="mac")),
        ("b", _session("voxd", None, "Music", host="linux")),
    )

    assert _hosts(menus) == [("linux", ["voxd"]), ("mac", ["voxd"])]


def test_a_headless_app_keeps_its_title_when_another_machines_app_leaves() -> None:
    menu = CallbackMenu()
    roster = ClientRoster()
    live = {
        ConnectionId("a"): _session("voxd", None, "Music", host="mac"),
        ConnectionId("b"): _session("voxd", None, "Music", host="linux"),
    }
    menu.read(NamedSessions.over(live, roster))
    del live[ConnectionId("a")]

    read = menu.read(NamedSessions.over(live, roster))

    assert _hosts(read) == [("linux", ["voxd"])]


def _project_menus(menus: list[Menu], top: str = "Projects") -> list[Menu]:
    return [e for e in _top(menus, top).items if isinstance(e, Menu)]


def test_a_checkout_submenu_declares_its_project_and_unnumbered_base() -> None:
    menus = _menus(
        ("a", _session("claude", "/a/lux", "Alerts")),
        ("b", _session("claude", "/b/lux", "Alerts")),
    )

    declared = [(m.label, m.project, m.base) for m in _project_menus(menus)]

    assert declared == [
        ("lux", "checkout\x1fmac\x1f/a/lux", "lux"),
        ("lux (2)", "checkout\x1fmac\x1f/b/lux", "lux"),
    ]


def test_a_headless_submenu_declares_its_session_key() -> None:
    menus = _menus(("a", _session("voxd", None, "Music", host="mac")))

    (host,) = _project_menus(menus, "Services")
    (menu,) = host.items
    assert isinstance(menu, Menu)

    assert (menu.base, (menu.project or "").startswith("session\x1f")) == (
        "voxd",
        True,
    )


def test_project_and_base_are_on_the_wire_only_when_set() -> None:
    plain = Menu(label="x", items=[])
    named = Menu(label="x", items=[], project="p", base="b")

    assert ("project" in plain.to_wire(), named.to_wire()["project"]) == (False, "p")


def test_sessions_at_the_root_share_one_submenu_whatever_they_are_called() -> None:
    menus = _menus(
        ("a", _session("claude", "/", "Alerts")),
        ("b", _session("codex", "/", "Build")),
    )

    assert _submenus(menus) == {"/": ["Alerts", "Build"]}


def test_a_host_submenu_declares_its_host_as_project_and_base() -> None:
    menus = _menus(("a", _session("voxd", None, "Music", kind="app", host="mac")))

    (host,) = _project_menus(menus, "Services")

    assert (host.label, host.project, host.base) == ("mac", "host\x1fmac", "mac")
