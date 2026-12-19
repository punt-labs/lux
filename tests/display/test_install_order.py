"""An earlier dial's scene is never installed after a later dial's (obligation O7).

The Hub clears the suspects an earlier dial left behind when it reads an ack on a
later one, which is sound only if the display has installed every scene of the earlier
dial before any of the later's. Two things give that order: the new dial's
``ConnectMessage`` precedes its scenes on its own stream, and handling it closes the
predecessor that declared the same ``HubId`` (DES-068), discarding every byte the
predecessor had not yet delivered; and a scene from a socket that has not identified
is refused.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from punt_lux.display import RenderLoop
from punt_lux.wire.model import ConnectMessage, SceneMessage, TextElement
from tests.display.inline_connections import clients_of, feed


def _sock(fd: int) -> MagicMock:
    sock = MagicMock()
    sock.send.side_effect = len
    sock.fileno.return_value = fd
    return sock


def _scene(scene_id: str) -> SceneMessage:
    return SceneMessage(
        id=scene_id,
        elements=[TextElement(id=f"{scene_id}-t", content="x")],
        frame_id=scene_id,
    )


_SAME_HUB = "pembroke\x1f123"


class TestAPredecessorIsClosedBeforeTheNewDialsFirstScene:
    def test_nothing_from_the_predecessor_is_installed_after_the_new_dial_identifies(
        self,
    ) -> None:
        loop = RenderLoop("/tmp/test-lux-install-order.sock")
        old, new = _sock(10), _sock(20)
        feed(loop, old, ConnectMessage(name="lux-mcp", kind="hub", hub_id=_SAME_HUB))
        feed(loop, old, _scene("before"))

        feed(loop, new, ConnectMessage(name="lux-mcp", kind="hub", hub_id=_SAME_HUB))
        feed(loop, old, _scene("late"))  # a byte the predecessor still held
        feed(loop, new, _scene("after"))

        assert loop._scenes.resolve_scene("before") is not None
        assert loop._scenes.resolve_scene("late") is None
        assert loop._scenes.resolve_scene("after") is not None

    def test_the_predecessor_is_gone_before_the_new_dial_installs_anything(
        self,
    ) -> None:
        loop = RenderLoop("/tmp/test-lux-install-order.sock")
        old, new = _sock(10), _sock(20)
        feed(loop, old, ConnectMessage(name="lux-mcp", kind="hub", hub_id=_SAME_HUB))

        feed(loop, new, ConnectMessage(name="lux-mcp", kind="hub", hub_id=_SAME_HUB))

        assert clients_of(loop) == {20}


class TestAnUnidentifiedSocketsSceneIsRefused:
    def test_it_is_not_installed_and_the_connection_ends(self) -> None:
        loop = RenderLoop("/tmp/test-lux-install-order.sock")
        stranger = _sock(10)

        feed(loop, stranger, _scene("s1"))

        assert loop._scenes.resolve_scene("s1") is None
        assert clients_of(loop) == set()
