"""A terminal nobody owns still shows why its path did not open."""

from __future__ import annotations

from unittest.mock import Mock

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.path_clicks import PathClick
from punt_lux.hub.terminal_notices import TerminalNotices
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.ids import ElementId
from punt_lux.wire.operations.common import OpError
from tests.hub.owned_frame_rig import Rig

_OWNER = ConnectionId("owner")


def test_the_message_is_written_on_a_terminal_its_owner_let_go() -> None:
    rig = Rig(GracePeriod.default())
    rig.connect(_OWNER)
    shown = rig.show(
        _OWNER,
        "shell",
        elements=[{"kind": "terminal", "id": "t", "session": "s1"}],
    )
    assert not isinstance(shown, OpError), shown
    display = rig.factory.display
    (scene_id,) = display.live_scene_ids()
    display._owners.release_all(_OWNER)  # as a departed owner leaves it
    notices = TerminalNotices(display, Mock())
    click = PathClick(scene_id, ElementId("t"), "s1", "a.py")

    notices.say(click, "words")

    elem = display.resolve(scene_id, ElementId("t"))
    assert isinstance(elem, TerminalElement)
    assert (display.owner_of(scene_id, ElementId("t")), elem.notice) == (None, "words")
    notices.clear(click)
