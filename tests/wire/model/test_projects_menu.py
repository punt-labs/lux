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
    return CallbackMenu.from_named(NamedSessions.over(live, ClientRoster()))


def _submenus(menus: list[Menu]) -> dict[str, list[str]]:
    (projects,) = menus
    return {
        entry.label: [i.label for i in entry.items if isinstance(i, MenuAction)]
        for entry in projects.items
        if isinstance(entry, Menu)
    }


def test_the_top_level_menu_is_named_projects() -> None:
    menus = _menus(("a", _session("claude", "/w/lux", "Beads")))

    assert [menu.label for menu in menus] == ["Projects"]


def test_two_sessions_in_one_repository_share_one_submenu() -> None:
    menus = _menus(
        ("a", _session("claude", "/w/lux", "Beads")),
        ("b", _session("claude", "/w/lux", "Build")),
    )

    assert _submenus(menus) == {"lux": ["Beads", "Build"]}


def test_two_sessions_with_the_same_item_label_number_the_items() -> None:
    menus = _menus(
        ("a", _session("claude", "/w/lux", "Beads")),
        ("b", _session("claude", "/w/lux", "Beads")),
    )

    assert _submenus(menus) == {"lux": ["Beads", "Beads (2)"]}


def test_two_checkouts_with_one_directory_name_stay_separate() -> None:
    menus = _menus(
        ("a", _session("claude", "/work/lux", "Beads")),
        ("b", _session("claude", "/forks/lux", "Beads")),
    )

    assert sorted(_submenus(menus)) == ["lux", "lux (2)"]


def test_one_path_on_two_machines_stays_separate() -> None:
    menus = _menus(
        ("a", _session("claude", "/w/lux", "Beads", host="mac")),
        ("b", _session("claude", "/w/lux", "Beads", host="pembroke")),
    )

    assert sorted(_submenus(menus)) == ["mac :: lux", "pembroke :: lux"]


def test_a_program_with_no_repository_keeps_a_submenu_named_for_itself() -> None:
    menus = _menus(
        ("a", _session("claude", "/w/lux", "Beads")),
        ("v", _session("voxd", None, "Music", kind="app")),
    )

    assert _submenus(menus) == {"lux": ["Beads"], "voxd": ["Music"]}


def test_items_sort_by_label_and_equal_labels_number_in_connection_order() -> None:
    menus = _menus(
        ("first", _session("claude", "/w/lux", "Build", "Beads")),
        ("second", _session("claude", "/w/lux", "Beads")),
    )
    (projects,) = menus
    (lux,) = [e for e in projects.items if isinstance(e, Menu)]
    beads = {i.label: i.id for i in lux.items if isinstance(i, MenuAction)}

    assert [i.label for i in lux.items if isinstance(i, MenuAction)] == [
        "Beads",
        "Beads (2)",
        "Build",
    ]
    assert "first" in beads["Beads"]
    assert "second" in beads["Beads (2)"]


def test_one_machine_leaves_the_host_out_of_the_label() -> None:
    menus = _menus(("a", _session("claude", "/w/lux", "Beads", host="mac")))

    assert list(_submenus(menus)) == ["lux"]


def test_a_second_machine_puts_each_submenu_under_its_host() -> None:
    menus = _menus(
        ("a", _session("claude", "/w/lux", "Beads", host="okinos")),
        ("b", _session("claude", "/w/lux", "Beads", host="pembroke")),
        ("v", _session("voxd", None, "Music", kind="app", host="okinos")),
    )

    assert sorted(_submenus(menus)) == [
        "okinos :: lux",
        "okinos :: voxd",
        "pembroke :: lux",
    ]


def test_one_checkout_is_one_submenu_with_two_frame_labels() -> None:
    live = {
        ConnectionId("a"): _session("claude", "/w/lux", "Beads"),
        ConnectionId("b"): _session("claude", "/w/lux", "Beads"),
    }
    named = NamedSessions.over(live, ClientRoster())

    submenus = _submenus(CallbackMenu.from_named(named))
    scopes = [named.named(cid, "?") for cid in live]

    assert (list(submenus), [n.scope_label for n in scopes if n]) == (
        ["lux"],
        ["lux", "lux (2)"],
    )
