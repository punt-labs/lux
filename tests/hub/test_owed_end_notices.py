"""Closing an owner frame asks a connected owner, and owes an absent one the end."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.hub_interaction_dispatch import HubInteractionDispatch
from punt_lux.operations.scene_deps import SceneOperationsDeps
from punt_lux.operations.scenes import SceneOperations
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.messages.end_notices import AckEndFrame, OwedEnd
from punt_lux.wire.model.messages.relay_frames import RefusalFrame, ReplyFrame
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation
from punt_lux.wire.operations import OpError, RenderRequest, Scope
from punt_lux.wire.operations.scene_results import SceneShown
from tests.hub.test_ws_listen import _CONN, _HEADERS, _eventually, _wired, _Wiring

if TYPE_CHECKING:
    import pytest
    from starlette.testclient import WebSocketTestSession


class _Recorder:
    def mark_dirty(self, scene_id: SceneId) -> None:
        """Ignore scene marks."""

    def mark_menus(self) -> None:
        """Ignore menu marks."""


def _scene(scene: str = "s1") -> SceneId:
    return SceneId(f"{_CONN}\x1f{scene}")


def _show(wiring: _Wiring, scene: str = "s1", frame: str = "board") -> SceneShown:
    deps = SceneOperationsDeps(wiring.display, _Recorder(), hub_element_factory, Hub())
    request = RenderRequest.parse(
        {
            "scene_id": scene,
            "elements": [{"kind": "text", "id": "t", "content": "hi"}],
            "frame": {"frame_id": frame, "lifetime": "owned", "end_action": "owner"},
        }
    )
    shown = SceneOperations(deps).render(request, scope=Scope.in_process(_CONN))
    assert not isinstance(shown, OpError), shown
    return shown


def _close(
    monkeypatch: pytest.MonkeyPatch,
    wiring: _Wiring,
    frame: str = "board",
    scene: str = "s1",
) -> None:
    """Press the close button of ``frame``'s scene through the real dispatch."""
    import punt_lux.hub as hub_module

    monkeypatch.setattr(hub_module, "hub_display", wiring.display)
    monkeypatch.setattr(hub_module, "hub_clients", wiring.clients)
    monkeypatch.setattr("punt_lux.hub.replicator_instance.hub_replicator", _Recorder())
    HubInteractionDispatch.dispatch(
        RemoteEventHandlerInvocation(
            element_id=ConnectionScopedId.compose(_CONN, frame),
            action="frame_end",
            event_kind="frame_end",
            scene_id=str(_scene(scene)),
        )
    )


def _has_leg(wiring: _Wiring) -> bool:
    session = wiring.clients.session_of(_CONN)
    return session is not None and session.listener is not None


def _away(wiring: _Wiring, *frames: tuple[str, str]) -> None:
    """Show each ``(scene, frame)`` as the owner, then let its socket drop."""
    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()
        for scene, frame in frames:
            _show(wiring, scene, frame)
    _eventually(lambda: not _has_leg(wiring))


def _asked(ws: WebSocketTestSession) -> dict[str, object]:
    """Read the end request the Hub relays to the connected owner."""
    request: dict[str, object] = ws.receive_json()
    assert request["kind"] == "request"
    return request


def test_owned_show_with_listen_leg_assigns_next_generation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wiring = _wired()
    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()
        first = _show(wiring)
        again = _show(wiring)
        _close(monkeypatch, wiring)
        _asked(ws)
        wiring.display.frames.remove_frame(ConnectionScopedId.compose(_CONN, "board"))
        after_removal = _show(wiring)

    assert (first.frame_generation, again.frame_generation) == (1, 1)
    assert after_removal.frame_generation == 2


def test_a_connected_owner_is_asked_to_end_the_frame_and_the_content_stays(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wiring = _wired()
    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()
        _show(wiring)

        _close(monkeypatch, wiring)
        request = _asked(ws)

        assert (request["service"], request["operation"]) == ("frame", "end")
        assert request["payload"] == {"frame_id": "board", "generation": 1}
        assert wiring.display.scene_roots(_scene()) != []
        assert wiring.display.frames.owed_ends(_CONN) == ()


def test_owner_refusal_leaves_the_content_and_is_logged(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    wiring = _wired()
    with (
        caplog.at_level(logging.ERROR),
        wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws,
    ):
        ws.receive_json()
        _show(wiring)
        _close(monkeypatch, wiring)
        request = _asked(ws)

        refusal = RefusalFrame(
            request_id=str(request["request_id"]), code="rejected", reason="busy"
        )
        ws.send_text(refusal.model_dump_json())
        _eventually(lambda: "owner did not end frame" in caplog.text)

    assert wiring.display.scene_roots(_scene()) != []


def test_a_second_x_before_the_owner_answers_sends_no_second_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wiring = _wired()
    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()
        _show(wiring)

        _close(monkeypatch, wiring)
        _close(monkeypatch, wiring)
        first = _asked(ws)
        ws.send_text(
            ReplyFrame(
                request_id=str(first["request_id"]), payload={}
            ).model_dump_json()
        )
        _eventually(lambda: not wiring.calls.is_pending(str(first["request_id"])))
        _close(monkeypatch, wiring)
        second = _asked(ws)

    assert _serial(second) == _serial(first) + 1


def _serial(request: dict[str, object]) -> int:
    """The counter part of a relayed request's id, ``c<boot>.<n>``."""
    return int(str(request["request_id"]).rsplit(".", 1)[1])


def test_x_on_owned_frame_with_owner_away_removes_content_and_records_notice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wiring = _wired()
    _away(wiring, ("s1", "board"))

    _close(monkeypatch, wiring)

    assert wiring.display.scene_roots(_scene()) == []
    assert wiring.display.frames.owed_ends(_CONN) == (
        OwedEnd(frame_id="board", generation=1),
    )


def test_x_on_owned_frame_never_waits_on_absent_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wiring = _wired()
    _away(wiring, ("s1", "board"))

    _close(monkeypatch, wiring)  # returns at once: no request waits on the owner

    assert wiring.display.scene_roots(_scene()) == []
    assert not wiring.calls.is_pending("t1.1")


def test_ready_frame_lists_every_owed_notice(monkeypatch: pytest.MonkeyPatch) -> None:
    wiring = _wired()
    _away(wiring, ("s1", "one"), ("s2", "two"))
    _close(monkeypatch, wiring, "one", "s1")
    _close(monkeypatch, wiring, "two", "s2")

    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ready = ws.receive_json()

    assert ready["owed_ends"] == [
        {"frame_id": "one", "generation": 1},
        {"frame_id": "two", "generation": 1},
    ]


def test_hub_forgets_notice_only_on_acknowledgement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wiring = _wired()
    _away(wiring, ("s1", "board"))
    _close(monkeypatch, wiring)

    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()
        assert wiring.display.frames.owed_ends(_CONN) != ()

        ws.send_text(AckEndFrame(frame_id="board", generation=1).model_dump_json())
        _eventually(lambda: wiring.display.frames.owed_ends(_CONN) == ())


def test_ready_frame_lists_unacknowledged_notice_again_after_dropped_reconnect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wiring = _wired()
    _away(wiring, ("s1", "board"))
    _close(monkeypatch, wiring)

    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        first = ws.receive_json()  # listed, but the connection drops before any ack
    _eventually(lambda: not _has_leg(wiring))
    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        second = ws.receive_json()

    assert (
        first["owed_ends"]
        == second["owed_ends"]
        == [{"frame_id": "board", "generation": 1}]
    )


def test_an_acknowledgement_for_an_older_generation_leaves_a_newer_end_owed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wiring = _wired()
    _away(wiring, ("s1", "board"))
    _close(monkeypatch, wiring)
    _away(wiring, ("s1", "board"))
    _close(monkeypatch, wiring)

    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()
        ws.send_text(AckEndFrame(frame_id="board", generation=1).model_dump_json())
        _eventually(lambda: len(wiring.display.frames.owed_ends(_CONN)) == 1)

    assert wiring.display.frames.owed_ends(_CONN) == (
        OwedEnd(frame_id="board", generation=2),
    )
