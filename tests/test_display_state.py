"""Unit tests for RenderLoop state machine logic.

These tests exercise protocol handling, event queue management, and update
patching — all pure logic that doesn't touch ImGui or OpenGL.
"""

from __future__ import annotations

import errno
import logging
from typing import Any
from unittest.mock import MagicMock

import pytest

from punt_lux.display import RenderLoop
from punt_lux.display.replica.node_open_pending import NodeOpenPending
from punt_lux.display.replica.popup_ledger import PopupSlot, PopupState
from punt_lux.display.replica.retired_elements import RetiredElements
from punt_lux.wire.model import (
    ButtonElement,
    CheckboxElement,
    Element,
    MenuMessage,
    PingMessage,
    RemoteEventHandlerInvocation,
    SceneMessage,
    SeparatorElement,
    TextElement,
)
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.interaction import ButtonClicked, ValueChanged


def _retired(*element_ids: str, scene: str = "s1") -> RetiredElements:
    """Return the ids a replaced scene lost, in the stub Hub's scene ``scene``."""
    ids = frozenset(element_ids)
    return RetiredElements(HubScopedKey(HubId.stub(), scene), ids, "replaced")


def _make_server() -> RenderLoop:
    """Create a RenderLoop without starting the socket or ImGui."""
    return RenderLoop("/tmp/test-lux-unit.sock")


def _make_scene(
    scene_id: str = "s1",
    elements: list[Element] | None = None,
) -> SceneMessage:
    if elements is None:
        elements = [
            TextElement(id="t1", content="Hello", style="heading"),
            ButtonElement(id="b1", label="Click"),
            SeparatorElement(),
        ]
    return SceneMessage(id=scene_id, elements=elements, frame_id=scene_id)


def _mock_sock() -> MagicMock:
    sock = MagicMock()
    sock.send.side_effect = len  # a real socket accepts the bytes and returns the count
    sock.fileno.return_value = 42
    return sock


def _mock_sock_fd(fd: int) -> MagicMock:
    """Create a mock socket with a specific fileno()."""
    sock = MagicMock()
    sock.send.side_effect = len  # a real socket accepts the bytes and returns the count
    sock.fileno.return_value = fd
    return sock


def _install_scene_owner(server: RenderLoop, scene_id: str, owner_fd: int) -> None:
    """Give ``scene_id`` a real owner, so scene-routed delivery can resolve it --
    the display never falls back to a broadcast once a scene owner is unknown."""
    server._scenes.handle_framed_scene(_make_scene(scene_id), owner_fd)


def _hub_sock(server: RenderLoop) -> MagicMock:
    """Create a mock socket already identified as ``kind="hub"``.

    A scene/menu/theme message installs only from an identified ``"hub"``
    fd; tests that install content use this instead of
    the identity-free :func:`_mock_sock`.
    """
    sock = _mock_sock()
    server._socket_listener.register_client_identity(
        sock.fileno(), kind="hub", name="test-hub", connect_time=0.0
    )
    return sock


# -----------------------------------------------------------------------
# P.1: _emit_event stamps scene_id and appends to queue (not recursion)
# -----------------------------------------------------------------------


class TestEmitEvent:
    def test_stamps_scene_id_and_appends(self) -> None:
        """_emit_event must stamp None scene_id and append to _event_queue."""
        server = _make_server()
        server._current_scene = HubScopedKey(HubId.stub(), "s1")

        event = RemoteEventHandlerInvocation(element_id="b1", action="click", ts=1.0)
        assert event.scene_id is None

        server._emit_event(event)

        assert len(server._event_queue) == 1
        queued = server._event_queue[0]
        assert (queued.scene_id, queued.hub_token) == ("s1", HubId.stub().wire_token)
        assert queued.element_id == event.element_id
        assert queued.action == event.action

    def test_preserves_existing_scene_id(self) -> None:
        """_emit_event must not overwrite a pre-set scene_id."""
        server = _make_server()
        server._current_scene = HubScopedKey(HubId.stub(), "s1")

        event = RemoteEventHandlerInvocation(
            element_id="b1", action="click", ts=1.0, scene_id="s2"
        )
        server._emit_event(event)

        assert len(server._event_queue) == 1
        assert server._event_queue[0].scene_id == "s2"

    def test_framed_scene_render_updates_current_scene(self) -> None:
        """Button clicks inside framed scenes were being stamped with
        stale or None scene_id because
        ``_render_framed_scene`` updated only the element renderer's view,
        not ``RenderLoop._current_scene``.  The stamp source must
        track the scene actually being rendered, regardless of whether it
        lives in a frame or a top-level tab.
        """
        from punt_lux.display.replica.frame import Frame
        from punt_lux.wire.model.frame_generation import FrameGeneration
        from punt_lux.wire.model.identity import HubId, HubScopedKey

        server = _make_server()
        # Empty element list — the scene_id assignment lives at the top of
        # _render_framed_scene, so the render loop never runs.  Keeps the
        # test free of ImGui context requirements.
        scene = SceneMessage(id="framed-1", elements=[], frame_id="framed-1")
        frame = Frame(
            hub=HubId.stub(),
            frame_id="f1",
            title="F1",
            owner_fds={42},
            scenes={"framed-1": scene},
            scene_order=["framed-1"],
            active_tab="framed-1",
            generation=FrameGeneration.never_shown(),
        )
        server._scenes._widget_state.open(HubScopedKey(HubId.stub(), "framed-1"))

        # Pretend an earlier tab render set _current_scene to a stale value.
        server._current_scene = HubScopedKey(HubId.stub(), "stale-tab")
        server._render_framed_scene(frame, "framed-1")
        assert server._current_scene == HubScopedKey(HubId.stub(), "framed-1")

    def test_no_scene_is_being_painted_once_the_framed_scene_is_done(self) -> None:
        """A toggle fired outside a scene's paint must not go to the last scene."""
        from punt_lux.display.replica.frame import Frame
        from punt_lux.kernel.programmer_error import ProgrammerError
        from punt_lux.wire.model.frame_generation import FrameGeneration
        from punt_lux.wire.model.identity import HubId, HubScopedKey

        server = _make_server()
        scene = SceneMessage(id="framed-1", elements=[], frame_id="framed-1")
        frame = Frame(
            hub=HubId.stub(),
            frame_id="f1",
            title="F1",
            owner_fds={42},
            scenes={"framed-1": scene},
            scene_order=["framed-1"],
            active_tab="framed-1",
            generation=FrameGeneration.never_shown(),
        )
        server._scenes._widget_state.open(HubScopedKey(HubId.stub(), "framed-1"))

        server._render_framed_scene(frame, "framed-1")

        with pytest.raises(ProgrammerError, match="no scene"):
            _ = server._imgui_renderer_factory.popups.scene

    def test_display_factory_local_publish_failure_is_loud(
        self,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        server = _make_server()
        button = server._luxd_factory.element_from_dict(
            {
                "kind": "button",
                "id": "publish-button",
                "label": "Publish",
                "handlers": [
                    {
                        "event": "click",
                        "factory": "noop",
                        "wrap": [
                            {"decorator": "publish", "topics": ["openTicket"]},
                        ],
                    }
                ],
            }
        )

        with caplog.at_level(logging.ERROR, logger="punt_lux.wire.model.element_abc"):
            button.fire(
                ButtonClicked(
                    scene_id=SceneId("scene"),
                    element_id=ElementId("publish-button"),
                    owner_id=ClientId("display"),
                )
            )

        assert "without a real PublishSink wired" in caplog.text

    def test_display_factory_checkbox_publish_handler_is_loud_and_updates_state(
        self,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        server = _make_server()
        checkbox = server._luxd_factory.element_from_dict(
            {
                "kind": "checkbox",
                "id": "publish-checkbox",
                "label": "Publish",
                "handlers": [
                    {
                        "event": "changed",
                        "factory": "noop",
                        "wrap": [
                            {"decorator": "publish", "topics": ["openTicket"]},
                        ],
                    }
                ],
            }
        )

        assert isinstance(checkbox, CheckboxElement)
        assert checkbox.handler_count(ValueChanged) == 2

        with caplog.at_level(logging.ERROR, logger="punt_lux.wire.model.element_abc"):
            checkbox.fire(
                ValueChanged(
                    scene_id=SceneId("scene"),
                    element_id=ElementId("publish-checkbox"),
                    owner_id=ClientId("display"),
                    value=True,
                )
            )

        assert checkbox.value is True
        assert "without a real PublishSink wired" in caplog.text


# -----------------------------------------------------------------------
# Fix 1: Scene replacement and clear must drain the event queue
# -----------------------------------------------------------------------


class TestEventQueueOnSceneChange:
    def test_new_scene_preserves_existing_events(self) -> None:
        server = _make_server()
        sock = _hub_sock(server)

        # Set up a scene via handle_message
        server._handle_message(sock, _make_scene())
        server._event_queue.append(
            RemoteEventHandlerInvocation(
                element_id="b1",
                action="b1",
                ts=1.0,
                value=True,
                scene_id="s1",
                hub_token=HubId.stub().wire_token,
            )
        )
        assert len(server._event_queue) == 1

        # Receive a new scene (different ID) — events from s1 persist
        new_scene = _make_scene(scene_id="s2")
        server._handle_message(sock, new_scene)

        assert len(server._event_queue) == 1
        assert server._scenes.resolve_scene("s2") is not None

    def test_same_scene_id_drains_stale_events(self) -> None:
        server = _make_server()
        sock = _hub_sock(server)

        # First scene has t1, b1, separator, and an extra button b2
        first = _make_scene(
            elements=[
                TextElement(id="t1", content="Hello", style="heading"),
                ButtonElement(id="b1", label="Keep"),
                ButtonElement(id="b2", label="Remove"),
            ]
        )
        server._handle_message(sock, first)
        # Event for b2 (will be removed in replacement)
        server._event_queue.append(
            RemoteEventHandlerInvocation(
                element_id="b2",
                action="b2",
                ts=1.0,
                value=True,
                scene_id="s1",
                hub_token=HubId.stub().wire_token,
            )
        )
        # Event for b1 (will survive in replacement)
        server._event_queue.append(
            RemoteEventHandlerInvocation(
                element_id="b1", action="b1", ts=1.0, value=True
            )
        )
        assert len(server._event_queue) == 2

        # Replace with scene that keeps t1, b1 but drops b2
        server._handle_message(sock, _make_scene())

        assert len(server._event_queue) == 1
        assert server._event_queue[0].element_id == "b1"

    def test_clear_message_clears_event_queue(self) -> None:
        server = _make_server()
        sock = _hub_sock(server)

        server._handle_message(sock, _make_scene())
        server._event_queue.append(
            RemoteEventHandlerInvocation(
                element_id="b1", action="b1", ts=1.0, value=True
            )
        )

        server._handle_clear()

        assert len(server._event_queue) == 0
        assert _scene_count(server) == 0

    def test_ping_does_not_clear_events(self) -> None:
        server = _make_server()
        sock = _hub_sock(server)

        server._handle_message(sock, _make_scene())
        server._event_queue.append(
            RemoteEventHandlerInvocation(
                element_id="b1", action="b1", ts=1.0, value=True
            )
        )

        server._handle_message(sock, PingMessage(ts=1.0))

        # Ping should not affect event queue
        assert len(server._event_queue) == 1

    def test_menu_message_stores_agent_menus(self) -> None:
        server = _make_server()
        sock = _hub_sock(server)
        menus = [{"label": "Tools", "items": [{"label": "Run", "id": "run"}]}]

        server._handle_message(sock, MenuMessage(menus=menus))

        held = server._menus.agent_menus
        assert [menu.label for menu in held] == ["Tools"]
        assert [line.label for _path, line in held[0].lines()] == ["Run"]

    def test_menu_message_replaces_previous_menus(self) -> None:
        server = _make_server()
        sock = _hub_sock(server)
        server._menus.replace_agent_menus([{"label": "Old", "items": []}])

        new_menus = [{"label": "New", "items": [{"label": "Go", "id": "go"}]}]
        server._handle_message(sock, MenuMessage(menus=new_menus))

        assert [menu.label for menu in server._menus.agent_menus] == ["New"]

    def test_a_malformed_menu_message_leaves_the_display_holding_nothing(self) -> None:
        server = _make_server()
        sock = _hub_sock(server)

        malformed: list[dict[str, Any]] = [{"label": "Tools", "items": 7}]

        server._handle_message(sock, MenuMessage(menus=malformed))

        assert server._menus.agent_menus == ()


# -----------------------------------------------------------------------
# Fix 2: _poll_clients skips sockets removed during error handling
# -----------------------------------------------------------------------


class TestPollClientsSkipsRemoved:
    def test_errored_socket_not_read(self) -> None:
        """A socket in both errored and readable sets should only be removed,
        not read from after removal."""
        server = _make_server()
        sock = _mock_sock()

        # Manually register the client
        server._socket_listener.clients.append(sock)
        from punt_lux.wire.model import FrameReader

        server._socket_listener._registry._readers[sock.fileno()] = FrameReader()

        # After _remove_client, sock should not be in _clients
        server._socket_listener.remove_client(sock)
        assert sock not in server._socket_listener.clients
        assert sock.fileno() not in server._socket_listener._registry._readers

        # _read_from_client on a removed socket should be a no-op
        # (reader lookup returns None)
        server._socket_listener._reader.read(sock)
        sock.recv.assert_not_called()

    def test_double_remove_is_idempotent(self) -> None:
        """Calling _remove_client twice must not crash."""
        server = _make_server()
        sock = _mock_sock()
        server._socket_listener.clients.append(sock)
        from punt_lux.wire.model import FrameReader

        server._socket_listener._registry._readers[sock.fileno()] = FrameReader()

        server._socket_listener.remove_client(sock)
        assert sock not in server._socket_listener.clients

        # Second call is a no-op, not a crash
        server._socket_listener.remove_client(sock)
        assert sock not in server._socket_listener.clients


# -----------------------------------------------------------------------
# Fix 4: Malformed messages disconnect client instead of crashing
# -----------------------------------------------------------------------


class TestMalformedMessageDisconnects:
    def test_invalid_json_disconnects_client(self) -> None:
        """A client sending invalid JSON should be disconnected, not crash."""
        server = _make_server()
        sock = _mock_sock()
        server._socket_listener.clients.append(sock)
        from punt_lux.wire.model import FrameReader

        reader = FrameReader()
        server._socket_listener._registry._readers[sock.fileno()] = reader

        # Feed a frame with invalid JSON (valid length prefix, bad payload)
        import struct

        bad_payload = b"not json"
        frame = struct.pack("!I", len(bad_payload)) + bad_payload
        sock.recv.return_value = frame

        server._socket_listener._reader.read(sock)

        # Client should be disconnected, not crash
        assert sock not in server._socket_listener.clients

    def test_unknown_message_type_keeps_client_connected(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A client sending an unknown message type is NOT disconnected.

        The frame is skipped undecoded and logged at WARNING with its type, so
        an old display carries on beside a newer Hub's new message kinds.
        """
        import json
        import struct

        server = _make_server()
        sock = _mock_sock()
        server._socket_listener.clients.append(sock)
        from punt_lux.wire.model import FrameReader

        reader = FrameReader()
        server._socket_listener._registry._readers[sock.fileno()] = reader

        payload = json.dumps({"type": "bogus"}).encode("utf-8")
        frame = struct.pack("!I", len(payload)) + payload
        sock.recv.return_value = frame

        with caplog.at_level("WARNING"):
            server._socket_listener._reader.read(sock)

        assert sock in server._socket_listener.clients
        assert "unknown type bogus" in caplog.text
        assert server._socket_listener._registry.reader_for(sock.fileno()) is reader
        assert reader.buffer_size == 0

    def test_known_type_missing_fields_disconnects_client(self) -> None:
        """A known message type missing required fields raises KeyError.

        _read_from_client catches KeyError and disconnects — prevents
        malformed but type-valid messages from crashing the display.
        """
        import json
        import struct

        server = _make_server()
        sock = _mock_sock()
        server._socket_listener.clients.append(sock)
        from punt_lux.wire.model import FrameReader

        reader = FrameReader()
        server._socket_listener._registry._readers[sock.fileno()] = reader

        # "scene" is a known type, but missing required "id" and "elements"
        payload = json.dumps({"type": "scene"}).encode("utf-8")
        frame = struct.pack("!I", len(payload)) + payload
        sock.recv.return_value = frame

        server._socket_listener._reader.read(sock)

        assert sock not in server._socket_listener.clients


class TestFlushEvents:
    def test_flush_clears_queue(self) -> None:
        server = _make_server()
        sock = _mock_sock()
        server._socket_listener.clients.append(sock)
        server._event_queue.append(
            RemoteEventHandlerInvocation(element_id="b1", action="click", ts=1.0)
        )

        server._flush_events()

        assert len(server._event_queue) == 0

    def test_flush_clears_queue_even_without_clients(self) -> None:
        server = _make_server()
        server._event_queue.append(
            RemoteEventHandlerInvocation(element_id="b1", action="click", ts=1.0)
        )

        server._flush_events()

        # Events are cleared to prevent stale accumulation
        assert len(server._event_queue) == 0

    def test_flush_noop_when_no_events(self) -> None:
        server = _make_server()
        sock = _mock_sock()
        server._socket_listener.clients.append(sock)

        server._flush_events()

        sock.send.assert_not_called()

    def test_flush_drops_a_scene_less_hub_less_event(self) -> None:
        """No scene, no declared Hub: dropped, never broadcast (W6)."""
        server = _make_server()
        sock1 = _mock_sock_fd(10)
        sock2 = _mock_sock_fd(20)
        server._socket_listener.clients.extend([sock1, sock2])
        server._socket_listener._registry._fd_to_client[10] = sock1
        server._socket_listener._registry._fd_to_client[20] = sock2
        server._event_queue.append(
            RemoteEventHandlerInvocation(element_id="button_x", action="click", ts=1.0)
        )

        server._flush_events()

        sock1.send.assert_not_called()
        sock2.send.assert_not_called()

    def test_flush_routes_a_menu_click_to_its_declared_hub_only(self) -> None:
        """A menu-bar click carries the Hub its menu was replicated from, so
        delivery names that one connection -- W6, never a broadcast."""
        from punt_lux.wire.model.identity import HubId

        server = _make_server()
        sock1 = _mock_sock_fd(10)
        sock2 = _mock_sock_fd(20)
        server._socket_listener.clients.extend([sock1, sock2])
        server._socket_listener._registry._fd_to_client[10] = sock1
        server._socket_listener._registry._fd_to_client[20] = sock2
        hub = HubId("voxd-host", 99)
        server._socket_listener.register_client_identity(
            10, kind="hub", name="voxd", connect_time=0.0, hub_id=hub
        )
        server._event_queue.append(
            RemoteEventHandlerInvocation(
                element_id="voxd\x1fmusic",
                action="menu",
                ts=1.0,
                value={"menu": "voxd", "item": "Music"},
                hub_token=hub.wire_token,
            )
        )

        server._flush_events()

        sock1.send.assert_called_once()
        sock2.send.assert_not_called()


class TestModalDismissRevertOnUndeliverable:
    """An undeliverable ``modal_closed`` must revert to Hub truth, not diverge.

    A modal dismiss is optimistic: the renderer latches the popup shut and fires
    ``ModalClosed`` toward the Hub. If that interaction never lands, the Hub
    still holds the modal open — so the popup waits to open again, and a
    non-modal drop leaves the dismissal untouched.
    """

    @staticmethod
    def _latch_modal(server: RenderLoop, scene_id: str, element_id: str) -> PopupSlot:
        """Return the slot of a modal the user has dismissed."""
        slot = server._scenes._popups.slot(
            HubScopedKey(HubId.stub(), scene_id), element_id
        )
        slot.close()
        return slot

    @staticmethod
    def _queue_modal_closed(server: RenderLoop, scene_id: str, element_id: str) -> None:
        server._event_queue.append(
            RemoteEventHandlerInvocation(
                element_id=element_id,
                action="changed",
                event_kind="modal_closed",
                scene_id=scene_id,
                hub_token=HubId.stub().wire_token,
                ts=1.0,
                value=0,
            )
        )

    def test_no_client_holds_modal_dismiss_within_bound(self) -> None:
        """A dropped connection holds the close for a reconnect, not reverts it."""
        server = _make_server()
        slot = self._latch_modal(server, "s1", "m1")
        self._queue_modal_closed(server, "s1", "m1")

        server._flush_events()  # no client connected; within the buffer bound

        # The modal stays dismissed -- the close is held for a reconnect, not lost.
        assert slot.state is PopupState.CLOSING
        assert not server._pending.is_empty
        assert len(server._event_queue) == 0

    def test_no_client_reverts_modal_dismiss_past_bound(self) -> None:
        """A close still undelivered past the buffer bound reverts to Hub truth."""
        from punt_lux.display.pending_interactions import PendingInteractions

        server = _make_server()
        server._pending = PendingInteractions(
            max_age=-1.0
        )  # any held event is past bound
        slot = self._latch_modal(server, "s1", "m1")
        self._queue_modal_closed(server, "s1", "m1")

        server._flush_events()  # no client; the close ages out immediately

        assert slot.state is PopupState.WAIT
        assert server._pending.is_empty
        assert len(server._event_queue) == 0

    def test_reconnect_delivers_held_modal_dismiss(self) -> None:
        """A held close delivers on reconnect and the dismiss latch holds."""
        server = _make_server()
        self._latch_modal(server, "s1", "m1")
        self._queue_modal_closed(server, "s1", "m1")
        server._flush_events()  # no client: the close is held

        sock = _mock_sock_fd(10)
        server._socket_listener.clients.append(sock)
        server._socket_listener._registry._fd_to_client[10] = sock
        _install_scene_owner(server, "s1", 10)
        server._socket_listener.register_client_identity(
            10, kind="hub", name="hub", connect_time=0.0
        )
        server._flush_events()  # client back: the held close is delivered

        sock.send.assert_called_once()
        assert server._pending.is_empty

    def test_dead_peer_removes_client_and_holds_the_close(self) -> None:
        """A dead-peer send removes the client; the close is held, not reverted now.

        A reconnect (or the keepalive) can still deliver the held close, so it must
        not be compensated the instant the peer dies -- only on aging out.
        """
        server = _make_server()
        sock = _mock_sock_fd(10)
        sock.send.side_effect = OSError("boom")
        server._socket_listener.clients.append(sock)
        from punt_lux.wire.model import FrameReader

        server._socket_listener._registry._readers[10] = FrameReader()
        server._socket_listener._registry._fd_to_client[10] = sock
        _install_scene_owner(server, "s1", 10)
        server._socket_listener.register_client_identity(
            10, kind="hub", name="hub", connect_time=0.0
        )
        slot = self._latch_modal(server, "s1", "m1")
        self._queue_modal_closed(server, "s1", "m1")

        server._flush_events()

        assert sock not in server._socket_listener.clients  # dead peer removed
        assert slot.state is PopupState.CLOSING  # held, not reverted
        assert not server._pending.is_empty

    def test_delivered_modal_dismiss_is_not_reverted(self) -> None:
        server = _make_server()
        sock = _mock_sock_fd(10)
        server._socket_listener.clients.append(sock)
        server._socket_listener._registry._fd_to_client[10] = sock
        _install_scene_owner(server, "s1", 10)
        server._socket_listener.register_client_identity(
            10, kind="hub", name="hub", connect_time=0.0
        )
        slot = self._latch_modal(server, "s1", "m1")
        self._queue_modal_closed(server, "s1", "m1")

        server._flush_events()

        sock.send.assert_called_once()
        # Delivered: the Hub will re-push the removal, so the dismissal must hold.
        assert slot.state is PopupState.CLOSING

    def test_non_modal_undelivered_event_leaves_latches_untouched(self) -> None:
        server = _make_server()
        slot = self._latch_modal(server, "s1", "m1")
        server._event_queue.append(
            RemoteEventHandlerInvocation(
                element_id="b1", action="click", scene_id="s1", ts=1.0
            )
        )

        server._flush_events()  # no client connected

        assert slot.state is PopupState.CLOSING


class TestFrameSendBudget:
    """One flush blocks by the shared frame budget once, not once per event."""

    def test_slow_peer_caps_the_frame_and_holds_the_remainder(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Many held events + a peer that always EAGAINs: one send is attempted.

        The shared deadline is spent by the first would-block, so delivery stops
        after one attempt (not one per event) and every event stays held, in
        order, for the next frame -- none dropped, none compensated.
        """

        # A ``select`` that never reports writability, so the first would-block
        # exhausts the budget with no real wait -- the cap is structural, not timed.
        def _never_writable(
            _r: list[object], _w: list[object], _x: list[object], _t: float
        ) -> tuple[list[object], list[object], list[object]]:
            return ([], [], [])

        from punt_lux.wire.model.identity import HubId

        monkeypatch.setattr(
            "punt_lux.kernel.bounded_send.select.select", _never_writable
        )
        server = _make_server()
        slow = _mock_sock_fd(10)
        slow.send.side_effect = BlockingIOError(errno.EAGAIN, "would block")
        server._socket_listener.clients.append(slow)
        server._socket_listener._registry._fd_to_client[10] = slow
        hub = HubId("slow-host", 1)
        server._socket_listener.register_client_identity(
            10, kind="hub", name="slow", connect_time=0.0, hub_id=hub
        )
        for i in range(8):  # eight menu clicks, all this Hub's, queued this frame
            server._event_queue.append(
                RemoteEventHandlerInvocation(
                    element_id=f"b{i}", action="click", ts=1.0, hub_token=hub.wire_token
                )
            )

        server._flush_events()

        # The budget is shared: only the first event's send was attempted, not all.
        assert slow.send.call_count == 1
        # Every click stays held, in order, for the next frame -- none lost.
        held = [ev.element_id for ev in server._pending.pending_events()]
        assert held == [f"b{i}" for i in range(8)]
        assert slow in server._socket_listener.clients  # the slow peer is kept

    def test_connection_dying_mid_flush_reholds_the_undelivered(self) -> None:
        """A client dying at the first send holds the rest for a reconnect, not lost.

        The drain-then-die path: delivery reads the buffer, the peer dies on the
        first send, and the undelivered suffix must stay held (a reconnect
        delivers it) rather than being destroyed at the failed send.
        """
        from punt_lux.wire.model import FrameReader
        from punt_lux.wire.model.identity import HubId

        server = _make_server()
        dead = _mock_sock_fd(10)
        dead.send.side_effect = OSError("boom")
        server._socket_listener.clients.append(dead)
        server._socket_listener._registry._fd_to_client[10] = dead
        server._socket_listener._registry._readers[10] = FrameReader()
        hub = HubId("dead-host", 1)
        server._socket_listener.register_client_identity(
            10, kind="hub", name="dead", connect_time=0.0, hub_id=hub
        )
        for i in range(4):
            server._event_queue.append(
                RemoteEventHandlerInvocation(
                    element_id=f"c{i}", action="click", ts=1.0, hub_token=hub.wire_token
                )
            )

        server._flush_events()

        assert dead not in server._socket_listener.clients  # dead peer removed
        held = [ev.element_id for ev in server._pending.pending_events()]
        assert held == [f"c{i}" for i in range(4)]  # every click re-held, none lost


class TestPendingSurvivesRemoval:
    """Clearing or replacing UI must drop the held interactions that targeted it."""

    def test_clear_evicts_held_interactions(self) -> None:
        """A clear removes the UI, so its held clicks must not deliver later."""
        server = _make_server()
        server._pending.admit(
            [RemoteEventHandlerInvocation(element_id="b1", action="click", ts=1.0)],
            now=100.0,
        )
        assert not server._pending.is_empty

        server._handle_clear()

        assert server._pending.is_empty  # held clicks for the cleared UI are gone

    def test_menu_clear_all_evicts_held_interactions(self) -> None:
        """The menu's clear-all path drops held interactions too."""
        server = _make_server()
        server._pending.admit(
            [RemoteEventHandlerInvocation(element_id="b1", action="click", ts=1.0)],
            now=100.0,
        )

        server._clear_all()

        assert server._pending.is_empty

    def test_stale_element_drops_its_held_interactions(self) -> None:
        """A replaced element's held clicks drop too, not just the queued ones."""
        server = _make_server()
        server._pending.admit(
            [
                RemoteEventHandlerInvocation(
                    element_id="gone",
                    action="click",
                    ts=1.0,
                    scene_id="s1",
                    hub_token=HubId.stub().wire_token,
                ),
                RemoteEventHandlerInvocation(
                    element_id="keep",
                    action="click",
                    ts=1.0,
                    scene_id="s1",
                    hub_token=HubId.stub().wire_token,
                ),
            ],
            now=100.0,
        )

        server._drain_stale_events(_retired("gone"))

        held = [ev.element_id for ev in server._pending.pending_events()]
        assert held == ["keep"]  # only the removed element's held click dropped

    def test_stale_element_s_queued_toggle_gives_its_hold_up(self) -> None:
        """A toggle still in the frame queue is compensated like a held one."""
        server = _make_server()
        sock = _hub_sock(server)
        server._handle_message(sock, _make_scene(scene_id="s1"))
        ws = server._scenes.widget_state_for("s1")
        assert ws is not None
        pending = NodeOpenPending(ws, "t")
        pending.hold("a", is_open=True)
        server._event_queue.append(
            RemoteEventHandlerInvocation(
                element_id="t",
                action="toggled",
                event_kind="node_toggled",
                scene_id="s1",
                hub_token=HubId.stub().wire_token,
                value={"node_id": "a", "open": True},
            )
        )

        server._drain_stale_events(_retired("t"))

        assert pending.confirm("a", authoritative=False) is False


# -----------------------------------------------------------------------
# Multi-scene (persistent dismissable tabs)
# -----------------------------------------------------------------------


def _scene_count(server: RenderLoop) -> int:
    """Total scenes the display holds, across every frame."""
    return server._scenes.scene_count


class TestMultiScene:
    def test_second_scene_creates_a_second_frame(self) -> None:
        """Two scenes with different ids self-frame into two separate frames."""
        server = _make_server()
        sock = _hub_sock(server)

        server._handle_message(sock, _make_scene(scene_id="s1"))
        server._handle_message(sock, _make_scene(scene_id="s2"))

        assert server._scenes.resolve_scene("s1") is not None
        assert server._scenes.resolve_scene("s2") is not None
        assert set(server._scenes.frames) == {"s1", "s2"}

    def test_same_scene_id_replaces_content(self) -> None:
        """Re-sending the same scene_id replaces content in its frame."""
        server = _make_server()
        sock = _hub_sock(server)

        server._handle_message(
            sock,
            _make_scene(
                scene_id="s1",
                elements=[TextElement(id="t1", content="Old")],
            ),
        )
        server._handle_message(
            sock,
            _make_scene(
                scene_id="s1",
                elements=[TextElement(id="t1", content="New")],
            ),
        )

        assert _scene_count(server) == 1
        scene = server._scenes.resolve_scene("s1")
        assert scene is not None
        elem = scene.elements[0]
        assert isinstance(elem, TextElement)
        assert elem.content == "New"

    def test_clear_removes_all_scenes(self) -> None:
        """The World-menu clear removes all scenes and resets tab state."""
        server = _make_server()
        sock = _hub_sock(server)

        server._handle_message(sock, _make_scene(scene_id="s1"))
        server._handle_message(sock, _make_scene(scene_id="s2"))
        server._handle_clear()

        assert _scene_count(server) == 0
        assert len(server._scenes.frames) == 0
        assert server._scenes.widget_state_count == 0

    def test_widget_state_isolated_per_scene(self) -> None:
        """Each scene gets its own WidgetState instance."""
        server = _make_server()
        sock = _hub_sock(server)

        server._handle_message(sock, _make_scene(scene_id="s1"))
        server._handle_message(sock, _make_scene(scene_id="s2"))

        ws1 = server._scenes.widget_state_for("s1")

        assert ws1 is not None
        ws2 = server._scenes.widget_state_for("s2")
        assert ws2 is not None

        ws1.set("slider1", 42)
        assert ws2.get("slider1") is None

    def test_empty_push_removes_a_scene_and_its_frame(self) -> None:
        """An empty push removes the scene from its frame and closes the frame."""
        server = _make_server()
        sock = _hub_sock(server)

        server._handle_message(sock, _make_scene(scene_id="s1"))
        server._handle_message(sock, _make_scene(scene_id="s2"))

        server._handle_message(sock, _make_scene(scene_id="s1", elements=[]))

        assert server._scenes.resolve_scene("s1") is None
        assert "s1" not in server._scenes.frames
        assert server._scenes.widget_state_for("s1") is None
        assert server._scenes.resolve_scene("s2") is not None

    def test_each_scene_is_its_frames_active_tab(self) -> None:
        """A self-framed scene is the active tab of the frame it creates."""
        server = _make_server()
        sock = _hub_sock(server)

        server._handle_message(sock, _make_scene(scene_id="s1"))
        assert server._scenes.frames["s1"].active_tab == "s1"

        server._handle_message(sock, _make_scene(scene_id="s2"))
        assert server._scenes.frames["s2"].active_tab == "s2"

    def test_dismiss_drains_events_for_dismissed_scene(self) -> None:
        """Dismissing a scene removes its unique events from the queue."""
        server = _make_server()
        sock = _hub_sock(server)

        # s1 has unique elements not shared with s2
        server._handle_message(
            sock,
            _make_scene(
                scene_id="s1",
                elements=[
                    ButtonElement(id="s1_btn", label="S1"),
                    TextElement(id="s1_txt", content="S1"),
                ],
            ),
        )
        server._handle_message(
            sock,
            _make_scene(
                scene_id="s2",
                elements=[ButtonElement(id="s2_btn", label="S2")],
            ),
        )

        # Queue events for s1's elements
        server._event_queue.append(
            RemoteEventHandlerInvocation(
                element_id="s1_btn",
                action="s1_btn",
                ts=1.0,
                value=True,
                scene_id="s1",
                hub_token=HubId.stub().wire_token,
            )
        )
        server._event_queue.append(
            RemoteEventHandlerInvocation(
                element_id="s1_txt",
                action="s1_txt",
                ts=1.0,
                value=True,
                scene_id="s1",
                hub_token=HubId.stub().wire_token,
            )
        )
        assert len(server._event_queue) == 2

        # Dismiss s1 — its events should be drained
        _sm = server._scenes
        _sm.dismiss_framed_scene(_sm.frames["s1"], "s1")

        assert len(server._event_queue) == 0

    def test_dismiss_preserves_events_from_other_scenes(self) -> None:
        """Dismissing one scene does not drain events from other scenes."""
        server = _make_server()
        sock = _hub_sock(server)

        server._handle_message(
            sock,
            _make_scene(
                scene_id="s1",
                elements=[ButtonElement(id="btn_s1", label="S1")],
            ),
        )
        server._handle_message(
            sock,
            _make_scene(
                scene_id="s2",
                elements=[ButtonElement(id="btn_s2", label="S2")],
            ),
        )

        # Events from both scenes
        server._event_queue.append(
            RemoteEventHandlerInvocation(
                element_id="btn_s1",
                action="btn_s1",
                ts=1.0,
                value=True,
                scene_id="s1",
                hub_token=HubId.stub().wire_token,
            )
        )
        server._event_queue.append(
            RemoteEventHandlerInvocation(
                element_id="btn_s2",
                action="btn_s2",
                ts=1.0,
                value=True,
                scene_id="s2",
                hub_token=HubId.stub().wire_token,
            )
        )

        # Dismiss s1 — only s1's events drained
        _sm = server._scenes
        _sm.dismiss_framed_scene(_sm.frames["s1"], "s1")

        assert len(server._event_queue) == 1
        assert server._event_queue[0].element_id == "btn_s2"

    def test_dismiss_preserves_events_for_shared_element_ids(self) -> None:
        """Dismissing a scene keeps the clicks of another scene sharing its ids."""
        server = _make_server()
        sock = _hub_sock(server)

        # Both scenes share element ID "shared_btn"
        server._handle_message(
            sock,
            _make_scene(
                scene_id="s1",
                elements=[
                    ButtonElement(id="shared_btn", label="S1"),
                    ButtonElement(id="s1_only", label="S1 Only"),
                ],
            ),
        )
        server._handle_message(
            sock,
            _make_scene(
                scene_id="s2",
                elements=[ButtonElement(id="shared_btn", label="S2")],
            ),
        )

        # A click names the scene that painted it: s1's two clicks, s2's one
        stub = HubId.stub().wire_token
        for element_id, scene_id in (
            ("shared_btn", "s1"),
            ("s1_only", "s1"),
            ("shared_btn", "s2"),
        ):
            server._event_queue.append(
                RemoteEventHandlerInvocation(
                    element_id=element_id,
                    action="click",
                    ts=1.0,
                    value=True,
                    scene_id=scene_id,
                    hub_token=stub,
                )
            )

        # Dismiss s1 — s1's clicks go, s2's click on its own shared_btn stays
        _sm = server._scenes
        _sm.dismiss_framed_scene(_sm.frames["s1"], "s1")

        assert [(e.element_id, e.scene_id) for e in server._event_queue] == [
            ("shared_btn", "s2")
        ]
