"""A path click carries screen text as data, and never into a log."""

from __future__ import annotations

import pytest

from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.interaction_errors import WrongKindError
from punt_lux.wire.model.messages.remote_handler_table import RemoteHandlerTable
from punt_lux.wire.model.messages.remote_invocation import (
    RemoteEventHandlerInvocation,
)
from punt_lux.wire.model.path_interaction import PathClicked


def _click(value: object) -> PathClicked:
    return PathClicked.from_wire(
        scene_id=SceneId("s"),
        element_id=ElementId("t"),
        owner_id=ClientId("c"),
        value=value,
    )


@pytest.mark.parametrize("value", ["", "a\nb.py", "a\x1b.py", "x" * 1101, 3])
def test_a_value_that_is_no_path_is_refused(value: object) -> None:
    with pytest.raises(WrongKindError):
        _click(value)


def test_the_repr_holds_no_path() -> None:
    assert "secret" not in repr(_click("/home/secret.py"))


def test_the_interaction_log_holds_no_path() -> None:
    sent = RemoteEventHandlerInvocation(
        element_id="t", action="t", event_kind="path_clicked", value="/home/a.py"
    )
    assert sent.to_log_entry()["value"] is None


def test_a_terminal_with_the_hubs_handler_declares_path_clicks() -> None:
    elem = TerminalElement(id="t", session="s")
    elem.add_handler(PathClicked, lambda _event: None)
    assert RemoteHandlerTable.of([elem]).wire() == {"t": {"path_clicked": 1}}
