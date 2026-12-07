"""Closing an owner frame asks a connected owner, and owes an absent one the end."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.hub_interaction_dispatch import HubInteractionDispatch
from punt_lux.hub.ws_listen import HubListenSession
from punt_lux.operations.scene_deps import SceneOperationsDeps
from punt_lux.operations.scenes import SceneOperations
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.messages.end_notices import AckEndFrame, OwedEnd
from punt_lux.wire.model.messages.relay_frames import RefusalFrame, ReplyFrame
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation
from punt_lux.wire.operations import RenderRequest, Scope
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


def _show(wiring: _Wiring, scene: str = "s1", frame: str = "board") -> FrameGeneration:
    """Show ``scene`` into an owner-ended frame; return the generation it reports."""
    deps = SceneOperationsDeps(wiring.display, _Recorder(), hub_element_factory, Hub())
    request = RenderRequest.parse(
        {
            "scene_id": scene,
            "elements": [{"kind": "text", "id": "t", "content": "hi"}],
            "frame": {"frame_id": frame, "lifetime": "owned", "end_action": "owner"},
        }
    )
    shown = SceneOperations(deps).render(request, scope=Scope.in_process(_CONN))
    assert isinstance(shown, SceneShown), shown
    assert shown.frame_generation is not None
    return shown.frame_generation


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
    scoped = ConnectionScopedId.compose(_CONN, frame)
    HubInteractionDispatch.dispatch(
        RemoteEventHandlerInvocation(
            element_id=scoped,
            action="frame_end",
            event_kind="frame_end",
            scene_id=str(_scene(scene)),
            value=wiring.display.frames.generation_of(scoped).model_dump(),
        )
    )


def _close_stale(
    monkeypatch: pytest.MonkeyPatch, wiring: _Wiring, generation: FrameGeneration
) -> None:
    """Deliver a close that was drawn on ``generation`` of the board frame."""
    import punt_lux.hub as hub_module

    monkeypatch.setattr(hub_module, "hub_display", wiring.display)
    monkeypatch.setattr(hub_module, "hub_clients", wiring.clients)
    monkeypatch.setattr("punt_lux.hub.replicator_instance.hub_replicator", _Recorder())
    HubInteractionDispatch.dispatch(
        RemoteEventHandlerInvocation(
            element_id=ConnectionScopedId.compose(_CONN, "board"),
            action="frame_end",
            event_kind="frame_end",
            scene_id=str(_scene()),
            value=generation.model_dump(),
        )
    )


def _has_leg(wiring: _Wiring) -> bool:
    session = wiring.clients.session_of(_CONN)
    return session is not None and session.listener is not None


def _away(wiring: _Wiring, *frames: tuple[str, str]) -> list[FrameGeneration]:
    """Show each ``(scene, frame)`` as the owner, then let its socket drop."""
    shown: list[FrameGeneration] = []
    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()
        shown = [_show(wiring, scene, frame) for scene, frame in frames]
    _eventually(lambda: not _has_leg(wiring))
    return shown


def _asked(ws: WebSocketTestSession) -> dict[str, object]:
    """Read the end request the Hub relays to the connected owner."""
    request: dict[str, object] = ws.receive_json()
    assert request["kind"] == "request"
    return request


def _serial(request: dict[str, object]) -> int:
    """The counter part of a relayed request's id, ``c<boot>.<n>``."""
    return int(str(request["request_id"]).rsplit(".", 1)[1])


def _reasked(
    monkeypatch: pytest.MonkeyPatch,
    wiring: _Wiring,
    ws: WebSocketTestSession,
    previous: dict[str, object],
) -> dict[str, object]:
    """Close until the Hub asks again: it frees the frame once the owner answered."""
    boot = str(previous["request_id"]).rsplit(".", 1)[0]
    next_id = f"{boot}.{_serial(previous) + 1}"

    def closed_and_asked() -> bool:
        _close(monkeypatch, wiring)
        return wiring.calls.is_pending(next_id)

    _eventually(closed_and_asked)
    return _asked(ws)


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

    assert (first.serial, again.serial) == (1, 1)
    assert after_removal.serial == 2
    assert after_removal.boot == first.boot


def test_a_connected_owner_is_asked_to_end_the_frame_and_the_content_stays(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wiring = _wired()
    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()
        generation = _show(wiring)

        _close(monkeypatch, wiring)
        request = _asked(ws)

        assert (request["service"], request["operation"]) == ("frame", "end")
        assert request["payload"] == {
            "frame_id": "board",
            "generation": generation.model_dump(),
        }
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


def test_a_successful_end_is_logged(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    wiring = _wired()
    with (
        caplog.at_level(logging.INFO),
        wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws,
    ):
        ws.receive_json()
        _show(wiring)
        _close(monkeypatch, wiring)
        request = _asked(ws)

        reply = ReplyFrame(request_id=str(request["request_id"]), payload={})
        ws.send_text(reply.model_dump_json())
        _eventually(lambda: "owner ended frame" in caplog.text)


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
        second = _reasked(monkeypatch, wiring, ws, first)

    assert _serial(second) == _serial(first) + 1


def test_an_owner_that_does_not_answer_in_time_keeps_its_content_and_is_logged(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    wiring = _wired(call_deadline_s=0.2)
    with (
        caplog.at_level(logging.ERROR),
        wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws,
    ):
        ws.receive_json()
        _show(wiring)
        _close(monkeypatch, wiring)
        _asked(ws)

        _eventually(lambda: "no answer before the deadline" in caplog.text)

    assert wiring.display.scene_roots(_scene()) != []
    assert wiring.display.frames.owed_ends(_CONN) == ()


def test_an_owner_that_drops_mid_request_is_treated_as_absent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wiring = _wired()
    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()
        generation = _show(wiring)
        _close(monkeypatch, wiring)
        _asked(ws)
    # the leg ended with the request unanswered: its call resolves as lost

    _eventually(lambda: wiring.display.scene_roots(_scene()) == [])
    assert wiring.display.frames.owed_ends(_CONN) == (
        OwedEnd(frame_id="board", generation=generation),
    )


def test_a_frame_shown_again_after_the_request_is_not_removed_by_a_lost_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wiring = _wired()
    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()
        _show(wiring)
        _close(monkeypatch, wiring)
        _asked(ws)
        wiring.display.frames.remove_frame(ConnectionScopedId.compose(_CONN, "board"))
        _show(wiring)

    _eventually(lambda: not _has_leg(wiring))
    assert wiring.display.scene_roots(_scene()) != []
    assert wiring.display.frames.owed_ends(_CONN) == ()


def test_a_relay_that_raises_is_logged_and_frees_the_frame_to_be_asked_again(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    attempts: list[str] = []

    def failing_relay(
        _session: HubListenSession,
        service: str,
        _operation: str,
        _payload: dict[str, object],
    ) -> object:
        attempts.append(service)
        raise RuntimeError("the leg broke")

    monkeypatch.setattr(HubListenSession, "relay", failing_relay)
    wiring = _wired()
    with (
        caplog.at_level(logging.ERROR),
        wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws,
    ):
        ws.receive_json()
        _show(wiring)

        _close(monkeypatch, wiring)
        _close(monkeypatch, wiring)

    assert attempts == ["frame", "frame"]
    assert "owner end request for frame" in caplog.text
    assert wiring.display.scene_roots(_scene()) != []


def test_x_on_owned_frame_with_owner_away_removes_content_and_records_notice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wiring = _wired()
    (generation,) = _away(wiring, ("s1", "board"))

    _close(monkeypatch, wiring)

    assert wiring.display.scene_roots(_scene()) == []
    assert wiring.display.frames.owed_ends(_CONN) == (
        OwedEnd(frame_id="board", generation=generation),
    )


def test_x_on_owned_frame_never_waits_on_absent_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wiring = _wired()
    _away(wiring, ("s1", "board"))

    _close(monkeypatch, wiring)  # returns at once: no request waits on the owner

    assert wiring.display.scene_roots(_scene()) == []


def test_ready_frame_lists_every_owed_notice(monkeypatch: pytest.MonkeyPatch) -> None:
    wiring = _wired()
    one, two = _away(wiring, ("s1", "one"), ("s2", "two"))
    _close(monkeypatch, wiring, "one", "s1")
    _close(monkeypatch, wiring, "two", "s2")

    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ready = ws.receive_json()

    assert ready["owed_ends"] == [
        {"frame_id": "one", "generation": one.model_dump()},
        {"frame_id": "two", "generation": two.model_dump()},
    ]


def test_hub_forgets_notice_only_on_acknowledgement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wiring = _wired()
    (generation,) = _away(wiring, ("s1", "board"))
    _close(monkeypatch, wiring)

    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()
        assert wiring.display.frames.owed_ends(_CONN) != ()

        ws.send_text(
            AckEndFrame(frame_id="board", generation=generation).model_dump_json()
        )
        _eventually(lambda: wiring.display.frames.owed_ends(_CONN) == ())


def test_ready_frame_lists_unacknowledged_notice_again_after_dropped_reconnect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wiring = _wired()
    (generation,) = _away(wiring, ("s1", "board"))
    _close(monkeypatch, wiring)

    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        first = ws.receive_json()  # listed, but the connection drops before any ack
    _eventually(lambda: not _has_leg(wiring))
    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        second = ws.receive_json()

    assert (
        first["owed_ends"]
        == second["owed_ends"]
        == [{"frame_id": "board", "generation": generation.model_dump()}]
    )


def test_an_acknowledgement_for_an_older_generation_leaves_a_newer_end_owed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wiring = _wired()
    (older,) = _away(wiring, ("s1", "board"))
    _close(monkeypatch, wiring)
    (newer,) = _away(wiring, ("s1", "board"))
    _close(monkeypatch, wiring)

    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()
        ws.send_text(AckEndFrame(frame_id="board", generation=older).model_dump_json())
        _eventually(lambda: len(wiring.display.frames.owed_ends(_CONN)) == 1)

    assert wiring.display.frames.owed_ends(_CONN) == (
        OwedEnd(frame_id="board", generation=newer),
    )


def test_a_stale_x_on_an_owner_frame_with_owner_away_removes_nothing_and_owes_nothing(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    wiring = _wired()
    (first,) = _away(wiring, ("s1", "board"))
    wiring.display.frames.remove_frame(ConnectionScopedId.compose(_CONN, "board"))
    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()
        replacement = _show(wiring)
    _eventually(lambda: not _has_leg(wiring))
    assert replacement != first

    with caplog.at_level(logging.WARNING):
        _close_stale(monkeypatch, wiring, first)

    assert wiring.display.scene_roots(_scene()) != []
    assert wiring.display.frames.owed_ends(_CONN) == ()
    assert "stale close" in caplog.text


def test_a_stale_x_on_an_owner_frame_is_refused_not_relayed_to_the_connected_owner(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    wiring = _wired()
    with wiring.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()
        first = _show(wiring)
        wiring.display.frames.remove_frame(ConnectionScopedId.compose(_CONN, "board"))
        _show(wiring)

        with caplog.at_level(logging.WARNING):
            _close_stale(monkeypatch, wiring, first)

        assert "stale close" in caplog.text
        _close(monkeypatch, wiring)
        request = _asked(ws)
        assert _serial(request) == 1
        assert wiring.display.scene_roots(_scene()) != []
