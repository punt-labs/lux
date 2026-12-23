"""The New terminal entry carries Mod+Return from registration to the Hub's menu."""

from __future__ import annotations

from punt_lux.display.keys.chord import Chord, Platform
from punt_lux.display.keys.key_layout import KeyLayout
from punt_lux.display.keys.key_map import MenuFire, MenuShortcut
from punt_lux.hub.client_session import ClientSession
from punt_lux.hub.member_entries import MemberEntries
from punt_lux.hub.named_sessions import NamedSession
from punt_lux.hub.roster_name import RosterName
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.operations.callback_fields import CallbackFields
from punt_lux.wire.operations.callbacks import RegisterCallbackRequest


class _Leg:
    def wake(self) -> None:
        """Nothing to deliver."""


def _action_shortcut(shortcut: str) -> str | None:
    request = RegisterCallbackRequest.parse(
        CallbackFields("terminal", "New terminal", shortcut=shortcut)
    )
    assert isinstance(request, RegisterCallbackRequest)
    session = (
        ClientSession(0.0)
        .with_identity(ClientIdentity(kind="mcp-session", name="luxd-pty"))
        .attached(_Leg())
        .with_callback(request.callback)
    )
    member = NamedSession(ConnectionId("c1"), RosterName.unnumbered("pty"), session)
    [action] = MemberEntries(member).actions()
    return action.shortcut


def test_registered_shortcut_reaches_the_hub_menu_item() -> None:
    assert _action_shortcut("Mod+Return") == "Mod+Return"


def test_no_shortcut_leaves_the_menu_item_without_one() -> None:
    assert _action_shortcut("") is None


def test_the_menu_item_shortcut_binds_ctrl_shift_return() -> None:
    mapped = (
        KeyLayout.defaults(Platform.OTHER)
        .keymap()
        .with_menu([MenuShortcut("terminal", "Mod+Return")])
    )
    assert mapped.resolve(Chord.lux("Return")) == MenuFire("terminal")
