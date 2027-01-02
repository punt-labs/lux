"""Queue order and Room context are independent of the terminal worker thread."""

from __future__ import annotations

from unittest.mock import Mock

from punt_lux.hub.path_clicks import PathClick, PlacedPathOpener
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.terminal_paths import TerminalPathOpening
from punt_lux.wire.model.ids import ElementId, SceneId
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.terminal_origin import TerminalOrigin


def test_a_queued_click_keeps_its_own_scope_and_checks_it_on_dispatch() -> None:
    rooms, worker, services, notices = Mock(), Mock(), Mock(), Mock()
    click = PathClick(SceneId("s"), ElementId("t"), "sess-1", "/file.txt")
    scope = Scope.on_behalf_of(ConnectionId("owner")).from_terminal(
        TerminalOrigin("sess-1")
    )
    rooms.terminal_click.return_value = scope
    placed = PlacedPathOpener(rooms, worker)
    placed.open(click)
    rooms.terminal_click.assert_called_once_with(
        click.scene_id, click.element_id, click.session
    )
    queued = worker.open.call_args.args[0]
    rooms.room_for.return_value = None
    opening = TerminalPathOpening(services, notices)
    opening.open(queued)
    services.open_files.assert_not_called()
    notices.clear.assert_not_called()
    rooms.terminal_click.return_value = None
    placed.open(click)
    worker.open.assert_called_once()
