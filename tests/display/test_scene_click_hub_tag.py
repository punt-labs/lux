"""Every click from a scene element names the Hub and scene that painted it."""

from __future__ import annotations

import logging
from unittest.mock import MagicMock

import pytest

from punt_lux.display import RenderLoop
from punt_lux.wire.model import (
    ButtonElement,
    Element,
    RemoteEventHandlerInvocation,
    SceneMessage,
    TextElement,
)
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId

_HUB_A = HubId("hub-a.invalid", 1)
_HUB_B = HubId("hub-b.invalid", 2)
_FD_A = 10
_FD_B = 20


def _scene(
    scene_id: str, *, with_files: bool, frame: str | None = None
) -> SceneMessage:
    elements: list[Element] = []
    if with_files:
        elements.append(ButtonElement(id="files", label="files"))
    elements.append(TextElement(id="t", content="x"))
    return SceneMessage(id=scene_id, elements=elements, frame_id=frame or scene_id)


def _show(server: RenderLoop, hub: HubId, fd: int, scene: SceneMessage) -> None:
    server._scenes.handle_framed_scene(scene, fd, hub)


def _click_in(
    server: RenderLoop, hub: HubId, scene_id: str, monkeypatch: pytest.MonkeyPatch
) -> RemoteEventHandlerInvocation:
    """Emit a click as the renderer does while painting ``scene_id`` of ``hub``."""
    monkeypatch.setattr(server, "_current_scene", HubScopedKey(hub, scene_id))
    server._emit_event(RemoteEventHandlerInvocation(element_id="files", action="click"))
    return server._event_queue[-1]


@pytest.fixture
def server() -> RenderLoop:
    return RenderLoop("/tmp/test-lux-unit.sock")


class TestSceneClickNamesItsHub:
    def test_click_carries_the_painting_hubs_token(
        self, server: RenderLoop, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _show(server, _HUB_A, _FD_A, _scene("main", with_files=True))

        event = _click_in(server, _HUB_A, "main", monkeypatch)

        assert (event.scene_id, event.hub_token) == ("main", _HUB_A.wire_token)

    def test_a_menu_click_keeps_its_own_token_and_no_scene(
        self, server: RenderLoop, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(server, "_current_scene", HubScopedKey(_HUB_A, "main"))
        menu = RemoteEventHandlerInvocation(
            element_id="m", action="click", hub_token=_HUB_B.wire_token
        )

        server._emit_event(menu)

        assert server._event_queue[-1] == menu


class TestTaggedClickLeavesWithItsElement:
    """P1: a click for an element a Hub no longer shows is not kept alive by
    another Hub showing an element with the same id in another scene."""

    def test_click_is_discarded_when_its_own_hub_replaces_its_scene(
        self, server: RenderLoop, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _show(server, _HUB_A, _FD_A, _scene("main", with_files=True))
        _show(server, _HUB_B, _FD_B, _scene("side", with_files=True))
        _click_in(server, _HUB_A, "main", monkeypatch)

        _show(server, _HUB_A, _FD_A, _scene("main", with_files=False))

        assert server._event_queue == []

    def test_other_hubs_click_survives_the_first_hubs_replacement(
        self, server: RenderLoop, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _show(server, _HUB_A, _FD_A, _scene("main", with_files=True))
        _show(server, _HUB_B, _FD_B, _scene("side", with_files=True))
        _click_in(server, _HUB_B, "side", monkeypatch)

        _show(server, _HUB_A, _FD_A, _scene("main", with_files=False))

        assert [e.hub_token for e in server._event_queue] == [_HUB_B.wire_token]

    def test_click_does_not_outlive_its_element_in_a_shared_scene_id(
        self, server: RenderLoop, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _show(server, _HUB_A, _FD_A, _scene("main", with_files=True))
        _show(server, _HUB_B, _FD_B, _scene("main", with_files=True))
        _click_in(server, _HUB_A, "main", monkeypatch)

        _show(server, _HUB_A, _FD_A, _scene("main", with_files=False))

        assert server._event_queue == []


class TestSurvivingClickRoutesToItsHub:
    """H2: a click routes by its token, never by the flattened scene owner map."""

    @pytest.mark.parametrize("a_first", [True, False])
    @pytest.mark.parametrize("painter", [_HUB_A, _HUB_B])
    def test_click_goes_to_the_hub_that_painted_it(
        self,
        server: RenderLoop,
        monkeypatch: pytest.MonkeyPatch,
        painter: HubId,
        a_first: bool,
    ) -> None:
        installs = [(_HUB_A, _FD_A), (_HUB_B, _FD_B)]
        for hub, fd in installs if a_first else reversed(installs):
            _show(server, hub, fd, _scene("main", with_files=True))
            server._socket_listener.register_client_identity(
                fd, kind="hub", name=str(fd), connect_time=0.0, hub_id=hub
            )
        event = _click_in(server, painter, "main", monkeypatch)

        socks = {_FD_A: object(), _FD_B: object()}
        server._socket_listener.fd_to_client.update(socks)  # type: ignore[arg-type]
        sent: list[object] = []
        sender = MagicMock()

        def record(sock: object, _msg: object) -> bool:
            sent.append(sock)
            return True

        sender.send_to_client.side_effect = record
        monkeypatch.setattr(server._interaction_delivery, "_sender", sender)
        server._interaction_delivery.deliver([event])

        assert sent == [socks[_FD_A if painter == _HUB_A else _FD_B]]


class TestMoveKeepsItsClicks:
    """P3: moving a scene to another frame loses nothing."""

    def test_clicks_survive_a_move_to_another_frame(
        self, server: RenderLoop, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _show(server, _HUB_A, _FD_A, _scene("main", with_files=True, frame="f1"))
        _click_in(server, _HUB_A, "main", monkeypatch)
        _click_in(server, _HUB_A, "main", monkeypatch)

        _show(server, _HUB_A, _FD_A, _scene("main", with_files=True, frame="f2"))

        assert len(server._event_queue) == 2


class TestEmptyPushLogsItsCause:
    """P4: a Hub's empty push is a clear, not a user dismissal."""

    def test_empty_push_logs_cleared(
        self,
        server: RenderLoop,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        _show(server, _HUB_A, _FD_A, _scene("main", with_files=True))
        _click_in(server, _HUB_A, "main", monkeypatch)

        with caplog.at_level(logging.INFO):
            server._scenes.handle_framed_scene(
                SceneMessage(id="main", elements=[], frame_id="main"), _FD_A, _HUB_A
            )

        assert "cause=cleared" in caplog.text
