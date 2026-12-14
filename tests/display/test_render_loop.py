"""RenderLoop — DES-068 wiring, and what a close tells the outside world.

``HubReconciliation`` (``tests/display/test_hub_reconciliation.py``) owns the
preemption and purge policy itself; these tests verify ``RenderLoop`` wires its
socket-callback dispatch to that policy correctly.

They also pin down the silence DES-065 R8 establishes. Where a window sits is
the Display's own business, so *no* close tells anyone anything — not the purge
that used to be exempted by a ``notify=False`` flag, and not the user's click on
the ✕, which used to send a ``frame_close`` the Hub answered by deleting the
frame's scenes. With both paths silent the flag has nothing left to distinguish,
so it is gone too.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal
from unittest.mock import MagicMock

from punt_lux.display import RenderLoop
from punt_lux.wire.model import (
    CallbackMenuMessage,
    ConnectMessage,
    HubManifestMessage,
    MenuMessage,
    RemoteEventHandlerInvocation,
    SceneMessage,
    TextElement,
    ThemeMessage,
)
from punt_lux.wire.model.identity import HubId

if TYPE_CHECKING:
    import pytest


def _make_server() -> RenderLoop:
    return RenderLoop("/tmp/test-lux-hub-reconciliation.sock")


def _mock_sock(fd: int) -> MagicMock:
    sock = MagicMock()
    sock.send.side_effect = len
    sock.fileno.return_value = fd
    return sock


def _make_scene(scene_id: str, frame_id: str | None = None) -> SceneMessage:
    return SceneMessage(
        id=scene_id,
        elements=[TextElement(id=f"{scene_id}-t", content="x")],
        frame_id=frame_id if frame_id is not None else scene_id,
    )


_HUB = HubId("pembroke", 123)
_HUB_B = HubId("orsett", 456)


class TestHandleConnectDispatch:
    def test_a_second_hub_identify_preempts_the_first_via_the_real_socket_listener(
        self,
    ) -> None:
        """A reconnect under the *same* HubId preempts its own predecessor."""
        server = _make_server()
        old_sock, new_sock = _mock_sock(10), _mock_sock(20)
        server._socket_listener.clients.append(old_sock)
        server._socket_listener.fd_to_client[10] = old_sock

        server._handle_message(
            old_sock,
            ConnectMessage(name="lux-mcp", kind="hub", hub_id="pembroke\x1f123"),
        )
        assert server._socket_listener.hub_fd_for(_HUB) == 10

        server._socket_listener.clients.append(new_sock)
        server._socket_listener.fd_to_client[20] = new_sock
        server._handle_message(
            new_sock,
            ConnectMessage(name="lux-mcp", kind="hub", hub_id="pembroke\x1f123"),
        )

        assert old_sock not in server._socket_listener.clients
        assert server._socket_listener.hub_fd_for(_HUB) == 20

    def test_two_distinct_hub_ids_sharing_a_name_both_stay_connected(self) -> None:
        """W11: preemption keys on HubId, never on the declared name -- every
        production Hub today declares the identical hardcoded name, so two
        genuinely distinct Hubs sharing that name must coexist rather than
        preempt one another."""
        server = _make_server()
        first_sock, second_sock = _mock_sock(10), _mock_sock(20)
        server._socket_listener.clients.append(first_sock)
        server._socket_listener.fd_to_client[10] = first_sock
        server._socket_listener.clients.append(second_sock)
        server._socket_listener.fd_to_client[20] = second_sock

        server._handle_message(
            first_sock,
            ConnectMessage(name="lux-mcp", kind="hub", hub_id="pembroke\x1f123"),
        )
        server._handle_message(
            second_sock,
            ConnectMessage(name="lux-mcp", kind="hub", hub_id="orsett\x1f456"),
        )

        first_sock.close.assert_not_called()
        assert first_sock in server._socket_listener.clients
        assert second_sock in server._socket_listener.clients
        assert server._socket_listener.hub_fd_for(_HUB) == 10
        assert server._socket_listener.hub_fd_for(_HUB_B) == 20

    def test_a_test_identify_is_recorded_without_preemption(self) -> None:
        server = _make_server()
        sock = _mock_sock(10)

        server._handle_message(
            sock, ConnectMessage(name="quarry", kind="test", hub_id="test.invalid\x1f0")
        )

        assert server._socket_listener.client_names[10] == "quarry"
        assert server._socket_listener.hub_fd_for(HubId("test.invalid", 0)) is None


class TestHandleManifestDispatch:
    def test_a_manifest_purges_a_ghost_scene_through_the_real_dispatch(self) -> None:
        server = _make_server()
        owner_sock = _mock_sock(10)
        server._socket_listener.register_client_identity(
            10, kind="hub", name="owner", connect_time=0.0
        )
        server._handle_message(owner_sock, _make_scene("s1"))
        assert server._scenes.resolve_scene("s1") is not None

        identify_sock = _mock_sock(20)
        hub_identify = ConnectMessage(
            name="lux-mcp", kind="hub", hub_id="pembroke\x1f123"
        )
        server._handle_message(identify_sock, hub_identify)
        server._handle_message(identify_sock, HubManifestMessage(scene_ids=()))

        assert server._scenes.resolve_scene("s1") is None


class TestAClosePassesNoWord:
    """No close reaches a client: not the Hub's purge, and no drain tells one."""

    def test_a_manifest_driven_purge_sends_no_frame_close_event(self) -> None:
        server = _make_server()
        owner_sock = _mock_sock(10)
        # Same HubId the reconnecting fd=20 below presents -- the realistic
        # DES-068 scenario: a fresh manifest from the same logical Hub, under
        # a new fd, purges that Hub's own orphaned scene from the old one.
        server._socket_listener.register_client_identity(
            10,
            kind="hub",
            name="owner",
            connect_time=0.0,
            hub_id=HubId("pembroke", 123),
        )
        server._socket_listener.clients.append(owner_sock)
        server._socket_listener.fd_to_client[10] = owner_sock
        server._handle_scene(owner_sock, _make_scene("s1", "f1"))
        owner_sock.send.reset_mock()  # drop the scene-install ack, not under test

        identify_sock = _mock_sock(20)
        hub_identify = ConnectMessage(
            name="lux-mcp", kind="hub", hub_id="pembroke\x1f123"
        )
        server._handle_message(identify_sock, hub_identify)
        server._handle_message(identify_sock, HubManifestMessage(scene_ids=()))

        # The purge silently drops the frame -- no frame_close reaches the
        # (already-superseded) owner's socket.
        owner_sock.send.assert_not_called()
        assert "f1" not in server._scenes.frames

    def test_dropping_a_frames_queued_interactions_removes_only_its_scenes(
        self,
    ) -> None:
        """A button in content the user ended must not fire afterwards.

        The drain is Display-local: it reaches nothing outside this process, and
        it is scoped by scene, so another frame's queued click stays.
        """
        server = _make_server()
        owner_sock = _mock_sock(10)
        server._socket_listener.register_client_identity(
            10, kind="hub", name="owner", connect_time=0.0
        )
        server._handle_scene(owner_sock, _make_scene("s1", "f1"))
        server._handle_scene(owner_sock, _make_scene("s2", "f2"))
        for scene_id in ("s1", "s2"):
            server._event_queue.append(
                RemoteEventHandlerInvocation(
                    element_id=f"{scene_id}-t", action="click", scene_id=scene_id
                )
            )

        server._drop_queued_interactions(["s1"])

        assert [e.element_id for e in server._event_queue] == ["s2-t"]


class TestConnectMessageStillDispatchesThroughHandleMessage:
    """Baseline regression guard for the dispatch table itself."""

    def test_connect_message_is_routed(self) -> None:
        server = _make_server()
        sock = _mock_sock(10)

        server._handle_message(
            sock, ConnectMessage(name="quarry", kind="test", hub_id="test.invalid\x1f0")
        )

        assert server._socket_listener.client_names[10] == "quarry"

    def test_an_unrelated_event_is_unaffected_by_the_new_wiring(self) -> None:
        server = _make_server()
        sock = _mock_sock(10)
        server._event_queue.append(
            RemoteEventHandlerInvocation(element_id="b1", action="click", ts=1.0)
        )

        server._handle_message(
            sock, ConnectMessage(name="quarry", kind="test", hub_id="test.invalid\x1f0")
        )

        assert len(server._event_queue) == 1  # untouched by the identify


class TestSceneRejectionFromTestKind:
    """A ``kind="test"`` connection may observe, not install (DES-068 ruling)."""

    def test_a_scene_from_a_test_kind_fd_is_rejected_and_the_fd_closed(self) -> None:
        server = _make_server()
        sock = _mock_sock(10)
        server._socket_listener.clients.append(sock)
        server._socket_listener.fd_to_client[10] = sock

        server._handle_message(
            sock, ConnectMessage(name="probe", kind="test", hub_id="test.invalid\x1f0")
        )
        server._handle_message(sock, _make_scene("s1"))

        assert server._scenes.resolve_scene("s1") is None
        sock.close.assert_called_once()
        assert sock not in server._socket_listener.clients

    def test_the_rejection_surfaces_via_list_errors(self) -> None:
        server = _make_server()
        sock = _mock_sock(10)
        server._socket_listener.clients.append(sock)
        server._socket_listener.fd_to_client[10] = sock

        server._handle_message(
            sock, ConnectMessage(name="probe", kind="test", hub_id="test.invalid\x1f0")
        )
        server._handle_message(sock, _make_scene("s1"))

        errors = server._query_router.handle_query("list_errors", None)
        assert errors.result is not None
        messages = [e["message"] for e in errors.result["errors"]]
        assert any("test-kind connection" in m for m in messages)

    def test_a_scene_from_a_hub_kind_fd_still_installs_normally(self) -> None:
        server = _make_server()
        sock = _mock_sock(10)
        server._socket_listener.clients.append(sock)
        server._socket_listener.fd_to_client[10] = sock

        server._handle_message(
            sock, ConnectMessage(name="lux-mcp", kind="hub", hub_id="pembroke\x1f123")
        )
        server._handle_message(sock, _make_scene("s1"))

        assert server._scenes.resolve_scene("s1") is not None
        assert sock in server._socket_listener.clients

    def test_a_scene_from_an_unidentified_fd_is_rejected_and_closed(self) -> None:
        """No ConnectMessage at all fails closed too.

        Distinct from ``kind="test"``: this fd never identified at all, so it
        has no attribution to install a scene under -- a strictly worse case
        than the declared observer, and rejected the same way.
        """
        server = _make_server()
        sock = _mock_sock(10)
        server._socket_listener.clients.append(sock)
        server._socket_listener.fd_to_client[10] = sock

        server._handle_message(sock, _make_scene("s1"))

        assert server._scenes.resolve_scene("s1") is None
        sock.close.assert_called_once()
        assert sock not in server._socket_listener.clients

    def test_the_unidentified_rejection_surfaces_via_list_errors(self) -> None:
        server = _make_server()
        sock = _mock_sock(10)
        server._socket_listener.clients.append(sock)
        server._socket_listener.fd_to_client[10] = sock

        server._handle_message(sock, _make_scene("s1"))

        errors = server._query_router.handle_query("list_errors", None)
        assert errors.result is not None
        messages = [e["message"] for e in errors.result["errors"]]
        assert any("unidentified connection" in m for m in messages)


class TestContentRejectionFromUnidentifiedFd:
    """Menu/callback-menu/theme also fail closed on an unidentified fd.

    Unlike scene, these were never restricted to ``kind="hub"`` -- an
    identified ``"test"`` fd may still install them; only a fd that never
    sent a ``ConnectMessage`` at all is new-rejected here.
    """

    def test_agent_menus_from_an_unidentified_fd_are_rejected(self) -> None:
        server = _make_server()
        sock = _mock_sock(10)

        server._handle_message(
            sock, MenuMessage(menus=[{"label": "File", "items": []}])
        )

        assert server._menus.agent_menus == ()

    def test_agent_menus_from_a_hub_kind_fd_still_install(self) -> None:
        server = _make_server()
        sock = _mock_sock(10)
        server._handle_message(
            sock, ConnectMessage(name="lux-mcp", kind="hub", hub_id="pembroke\x1f123")
        )

        server._handle_message(
            sock, MenuMessage(menus=[{"label": "File", "items": []}])
        )

        assert len(server._menus.agent_menus) == 1

    def test_agent_menus_from_a_test_kind_fd_still_install(self) -> None:
        server = _make_server()
        sock = _mock_sock(10)
        server._handle_message(
            sock, ConnectMessage(name="probe", kind="test", hub_id="test.invalid\x1f0")
        )

        server._handle_message(
            sock, MenuMessage(menus=[{"label": "File", "items": []}])
        )

        assert len(server._menus.agent_menus) == 1

    def test_callback_menus_from_an_unidentified_fd_are_rejected(self) -> None:
        server = _make_server()
        sock = _mock_sock(10)

        server._handle_message(
            sock, CallbackMenuMessage(submenus=[{"label": "Projects", "items": []}])
        )

        assert server._menus.callback_menus == ()

    def test_callback_menus_from_a_hub_kind_fd_still_install(self) -> None:
        server = _make_server()
        sock = _mock_sock(10)
        server._handle_message(
            sock, ConnectMessage(name="lux-mcp", kind="hub", hub_id="pembroke\x1f123")
        )

        server._handle_message(
            sock, CallbackMenuMessage(submenus=[{"label": "Projects", "items": []}])
        )

        assert len(server._menus.callback_menus) == 1

    def test_theme_from_an_unidentified_fd_is_rejected(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """An empty ``_themes`` list makes an applied theme log 'Unknown theme'."""
        server = _make_server()
        sock = _mock_sock(10)

        with caplog.at_level("WARNING"):
            server._handle_message(sock, ThemeMessage(theme="imgui_colors_light"))

        assert not any("Unknown theme" in r.message for r in caplog.records)
        assert server._settings.current_theme == "imgui_colors_dark"

    def test_theme_from_a_hub_kind_fd_still_applies(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        server = _make_server()
        sock = _mock_sock(10)
        server._handle_message(
            sock, ConnectMessage(name="lux-mcp", kind="hub", hub_id="pembroke\x1f123")
        )

        with caplog.at_level("WARNING"):
            server._handle_message(sock, ThemeMessage(theme="imgui_colors_light"))

        assert any("Unknown theme" in r.message for r in caplog.records)

    def test_the_unidentified_menu_rejection_surfaces_via_list_errors(self) -> None:
        server = _make_server()
        sock = _mock_sock(10)

        server._handle_message(
            sock, MenuMessage(menus=[{"label": "File", "items": []}])
        )

        errors = server._query_router.handle_query("list_errors", None)
        assert errors.result is not None
        messages = [e["message"] for e in errors.result["errors"]]
        assert any("unidentified" in m and "MenuMessage" in m for m in messages)


class TestClientDisconnectRetiresHubMenus:
    """_on_client_disconnected reads hub_id_of(fd) to retire a departed Hub's
    menus -- so the fd -> HubId mapping must survive through the disconnect
    callback (the ordering ClientRegistry.forget_connection/forget_hub_id
    establishes: identity/reader state drops first, the callback runs while
    hub_id_of(fd) still resolves, and only then is the HubId itself dropped).
    """

    def test_a_disconnecting_hubs_agent_and_callback_menus_are_removed(self) -> None:
        server = _make_server()
        sock = _mock_sock(10)
        server._socket_listener.clients.append(sock)
        server._socket_listener.fd_to_client[10] = sock

        server._handle_message(
            sock, ConnectMessage(name="lux-mcp", kind="hub", hub_id="pembroke\x1f123")
        )
        server._handle_message(
            sock, MenuMessage(menus=[{"label": "File", "items": []}])
        )
        server._handle_message(
            sock, CallbackMenuMessage(submenus=[{"label": "Projects", "items": []}])
        )
        assert len(server._menus.agent_menus) > 0
        assert len(server._menus.callback_menus) > 0

        server._socket_listener.remove_client(sock)

        assert len(server._menus.agent_menus) == 0
        assert len(server._menus.callback_menus) == 0


class TestRestartedHubLeavesOneProjectsMenu:
    """A Hub that restarts under a new pid never leaves its old menu behind."""

    @staticmethod
    def _connect(server: RenderLoop, fd: int, pid: int) -> MagicMock:
        sock = _mock_sock(fd)
        server._socket_listener.clients.append(sock)
        server._socket_listener.fd_to_client[fd] = sock
        server._handle_message(
            sock,
            ConnectMessage(name="lux-mcp", kind="hub", hub_id=f"pembroke\x1f{pid}"),
        )
        server._handle_message(
            sock, CallbackMenuMessage(submenus=[{"label": "Projects", "items": []}])
        )
        return sock

    def test_the_old_hubs_menu_goes_when_it_disconnects_after_the_new_one_connects(
        self,
    ) -> None:
        server = _make_server()
        old = self._connect(server, 10, 100)
        self._connect(server, 11, 200)

        server._socket_listener.remove_client(old)

        assert len(server._menus.callback_menus) == 1

    def test_the_old_hubs_menu_goes_when_it_disconnects_before_the_new_one_connects(
        self,
    ) -> None:
        server = _make_server()
        old = self._connect(server, 10, 100)
        server._socket_listener.remove_client(old)
        self._connect(server, 11, 200)

        assert len(server._menus.callback_menus) == 1


class TestOnlyHubsCountAsHubs:
    """The Hub rung of a title appears only when two real Hubs are connected."""

    @staticmethod
    def _identify(
        server: RenderLoop, fd: int, kind: Literal["hub", "test"], hub_id: str
    ) -> MagicMock:
        sock = _mock_sock(fd)
        server._socket_listener.clients.append(sock)
        server._socket_listener.fd_to_client[fd] = sock
        server._handle_message(
            sock, ConnectMessage(name="probe", kind=kind, hub_id=hub_id)
        )
        return sock

    def test_a_test_connection_beside_one_hub_does_not_make_two_hubs(self) -> None:
        server = _make_server()
        self._identify(server, 10, "hub", "pembroke\x1f100")
        self._identify(server, 11, "test", HubId.stub().wire_token)

        assert not server._addressing._book.hub_ambiguous()

    def test_a_restarted_hub_is_one_hub(self) -> None:
        server = _make_server()
        old = self._identify(server, 10, "hub", "pembroke\x1f100")
        self._identify(server, 11, "hub", "pembroke\x1f200")
        server._socket_listener.remove_client(old)

        assert not server._addressing._book.hub_ambiguous()


class TestTheQueriesTheLoopRegisters:
    """The reports owned by the listener and the menus answer through the router."""

    def test_list_clients_is_answered_from_the_listener(self) -> None:
        server = _make_server()

        response = server.query_router.handle_query("list_clients", None)

        assert response.error is None
        assert response.result == {"clients": []}

    def test_list_menus_is_answered_from_the_menus_the_display_holds(self) -> None:
        server = _make_server()

        response = server.query_router.handle_query("list_menus", None)

        assert response.error is None
        assert response.result == server._menus.inventory_report()


class TestTheRunnerCallbacksAreBound:
    def test_the_capture_hooks_are_the_turns_before_and_after_swap(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The frame-turn ordering test drives before_swap/after_swap by hand; this
        # proves the native runner is handed those exact bound methods, so the
        # capture hook is not a method nothing ever calls.
        import tempfile
        from pathlib import Path
        from typing import Any

        from imgui_bundle import immapp

        from punt_lux.display.socket_server import SocketListener
        from punt_lux.service.display_paths import DisplayPaths

        captured: list[Any] = []  # runner params: imgui_bundle ships no stubs

        def fake_run(params: Any, _addons: Any) -> None:  # untyped third party
            captured.append(params)

        def claimed(_listener: SocketListener, _path: Path) -> bool:
            return True

        def no_pid(_paths: DisplayPaths) -> None:
            return None

        monkeypatch.setattr(immapp, "run", fake_run)
        monkeypatch.setattr(SocketListener, "setup", claimed)
        monkeypatch.setattr(DisplayPaths, "write_pid", no_pid)
        sock = Path(tempfile.mkdtemp(prefix="lux-")) / "d.sock"
        loop = RenderLoop(str(sock))

        loop.run()

        (params,) = captured
        turn = loop._turn
        assert params.callbacks.before_swap == turn.before_swap
        assert params.callbacks.after_swap == turn.after_swap
