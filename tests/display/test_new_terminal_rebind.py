"""A keymap rebind of New terminal reaches the item as the Hub really sends it.

The Hub never sends a bare ``terminal`` id: it stamps every leaf with its kind
and its owning connection. These tests build the menus with the Hub's own code
and decode them with the Display's, so the id is the one a real Display holds.
"""

from __future__ import annotations

from punt_lux.display.keys.chord import Platform
from punt_lux.display.keys.key_layout import KeyLayout
from punt_lux.display.replica.hub_sections import HubSections
from punt_lux.display.replica.replicated_menus import ReplicatedMenus
from punt_lux.hub.client_session import ClientSession
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.model.menu_models import Menu, MenuAction
from punt_lux.wire.model.session_callback import SessionCallback
from tests.hub.test_callback_menu import _menus, _SilentLeg
from tests.menu_doubles import ignore


def _terminal_daemon() -> ClientSession:
    """The session luxd-pty holds, with New terminal as it registers it."""
    return (
        ClientSession(0.0)
        .with_identity(ClientIdentity.terminal_daemon(lease_ttl=30))
        .attached(_SilentLeg())
        .with_callback(
            SessionCallback(id="terminal", label="New terminal", shortcut="Mod+Return")
        )
    )


def _shown(menus: ReplicatedMenus) -> list[str]:
    """Return the shortcut each Hub item shows once new-terminal is Mod+K."""
    layout = KeyLayout.requested(Platform.OTHER, {"new-terminal": "Mod+K"})
    sections = HubSections(ignore, ignore, layout.hub_chords())
    return [b.shortcut.shortcut for s in sections.of(menus) for b in s.bindings()]


def test_the_rebind_reaches_new_terminal_as_the_hub_sends_it() -> None:
    sent = [menu.to_wire() for menu in _menus(("pty", _terminal_daemon()))]
    menus = ReplicatedMenus()
    menus.replace_callback_menus(sent, HubId.stub())

    assert _shown(menus) == ["Mod+K"]


def test_an_agent_menu_item_called_terminal_keeps_its_own_shortcut() -> None:
    agent = Menu(
        label="Tools",
        items=[MenuAction(id="terminal", label="Open log", shortcut="Mod+L")],
    )
    sent = [agent.stamped_for(ConnectionId("agent")).to_wire()]
    menus = ReplicatedMenus()
    menus.replace_agent_menus(sent, HubId.stub())

    assert _shown(menus) == ["Mod+L"]
