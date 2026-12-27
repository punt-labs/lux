"""RenderLoop — DES-068 wiring, and what a close tells the outside world.

The connection thread decides who is a Hub, who preempts whom and which frames a
client may send (``tests/display/connection``); these tests run the real
``PeerHandler`` inline (``tests/display/inline_connections.py``) and verify that
``RenderLoop`` applies what it decides: the preemption and purge policy, the content
gates and the retirement of a departed Hub's menus.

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
from punt_lux.display.monitor_work_area import MonitorWorkArea
from punt_lux.display.theme.style_writer import ImGuiStyleWriter
from punt_lux.wire.model import (
    CallbackMenuMessage,
    HubManifestMessage,
    MenuMessage,
    SceneMessage,
    TextElement,
    ThemeMessage,
)
from punt_lux.wire.model.identity import HubId
from tests.display.inline_connections import (
    admit,
    clients_of,
    depart,
    feed,
    identify,
    name_of,
)

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _make_server() -> RenderLoop:
    return RenderLoop("/tmp/test-lux-hub-reconciliation.sock")


def _make_scene(scene_id: str, frame_id: str | None = None) -> SceneMessage:
    return SceneMessage(
        id=scene_id,
        elements=[TextElement(id=f"{scene_id}-t", content="x")],
        frame_id=frame_id if frame_id is not None else scene_id,
    )


_HUB = HubId("pembroke", 123)
_HUB_B = HubId("orsett", 456)
_FILE_MENU = MenuMessage(menus=[{"label": "File", "items": []}])
_PROJECTS_MENU = CallbackMenuMessage(submenus=[{"label": "Projects", "items": []}])


def _errors(server: RenderLoop) -> list[str]:
    errors = server.query_router.handle_query("list_errors", None)
    assert errors.result is not None
    return [e["message"] for e in errors.result["errors"]]


class TestHandleConnectDispatch:
    def test_a_second_hub_identify_preempts_the_first(self) -> None:
        """A reconnect under the *same* HubId preempts its own predecessor."""
        server = _make_server()
        identify(server, 10, name="lux-mcp", hub_id=_HUB)

        identify(server, 20, name="lux-mcp", hub_id=_HUB)

        assert clients_of(server) == {20}

    def test_two_distinct_hub_ids_sharing_a_name_both_stay_connected(self) -> None:
        """W11: preemption keys on HubId, never on the declared name -- every
        production Hub today declares the identical hardcoded name, so two
        genuinely distinct Hubs sharing that name must coexist rather than
        preempt one another."""
        server = _make_server()

        identify(server, 10, name="lux-mcp", hub_id=_HUB)
        identify(server, 20, name="lux-mcp", hub_id=_HUB_B)

        assert clients_of(server) == {10, 20}

    def test_a_test_identify_is_recorded_without_preemption(self) -> None:
        server = _make_server()
        identify(server, 10, name="lux-mcp", hub_id=_HUB)

        identify(server, 11, kind="test", name="quarry", hub_id=HubId.stub())

        assert name_of(server, 11) == "quarry"
        assert clients_of(server) == {10, 11}


class TestHandleManifestDispatch:
    def test_a_manifest_purges_a_ghost_scene_through_the_real_dispatch(self) -> None:
        server = _make_server()
        identify(server, 10, name="owner")
        feed(server, 10, _make_scene("s1"))
        depart(server, 10)  # its scene stays, with no live Hub to own it
        assert server._scenes.resolve_scene("s1") is not None

        identify(server, 20, name="lux-mcp", hub_id=_HUB)
        feed(server, 20, HubManifestMessage(scene_ids=()))

        assert server._scenes.resolve_scene("s1") is None


class TestAClosePassesNoWord:
    """No close reaches a client: not the Hub's purge, and no drain tells one."""

    def test_a_manifest_driven_purge_sends_no_frame_close_event(self) -> None:
        server = _make_server()
        # Same HubId the reconnecting fd=20 below presents -- the realistic
        # DES-068 scenario: a fresh manifest from the same logical Hub, under
        # a new fd, purges that Hub's own orphaned scene from the old one.
        identify(server, 10, name="owner", hub_id=_HUB)
        feed(server, 10, _make_scene("s1", "f1"))

        identify(server, 20, name="lux-mcp", hub_id=_HUB)
        feed(server, 20, HubManifestMessage(scene_ids=()))

        # The purge silently drops the frame -- nothing is posted for the
        # (already-superseded) owner.
        assert server._intake.handoff.outbox.drain() == ()
        assert "f1" not in server._scenes.frames


class TestSceneRejectionFromTestKind:
    """A ``kind="test"`` connection may observe, not install (DES-068 ruling)."""

    def test_a_scene_from_a_test_kind_fd_is_rejected_and_the_fd_closed(self) -> None:
        server = _make_server()
        identify(server, 10, kind="test", name="probe")

        decision = feed(server, 10, _make_scene("s1"))

        assert server._scenes.resolve_scene("s1") is None
        assert not decision.keep_open
        assert clients_of(server) == frozenset()

    def test_the_rejection_surfaces_via_list_errors(self) -> None:
        server = _make_server()
        identify(server, 10, kind="test", name="probe")

        feed(server, 10, _make_scene("s1"))

        assert any("test-kind connection" in m for m in _errors(server))

    def test_a_scene_from_a_hub_kind_fd_still_installs_normally(self) -> None:
        server = _make_server()
        identify(server, 10, name="lux-mcp", hub_id=_HUB)

        feed(server, 10, _make_scene("s1"))

        assert server._scenes.resolve_scene("s1") is not None
        assert clients_of(server) == {10}

    def test_a_scene_from_an_unidentified_fd_is_rejected_and_closed(self) -> None:
        """No ConnectMessage at all fails closed too.

        Distinct from ``kind="test"``: this fd never identified at all, so it
        has no attribution to install a scene under -- a strictly worse case
        than the declared observer, and rejected the same way.
        """
        server = _make_server()
        admit(server, 10)

        decision = feed(server, 10, _make_scene("s1"))

        assert server._scenes.resolve_scene("s1") is None
        assert not decision.keep_open
        assert clients_of(server) == frozenset()

    def test_the_unidentified_rejection_surfaces_via_list_errors(self) -> None:
        server = _make_server()
        admit(server, 10)

        feed(server, 10, _make_scene("s1"))

        assert any("unidentified connection" in m for m in _errors(server))


class TestContentRejectionFromUnidentifiedFd:
    """Menu/callback-menu/theme also fail closed on an unidentified fd.

    Unlike scene, these were never restricted to ``kind="hub"`` -- an
    identified ``"test"`` fd may still install them; only a fd that never
    sent a ``ConnectMessage`` at all is new-rejected here.
    """

    def test_agent_menus_from_an_unidentified_fd_are_rejected(self) -> None:
        server = _make_server()
        admit(server, 10)

        feed(server, 10, _FILE_MENU)

        assert server._menus.agent_menus == ()

    def test_agent_menus_from_a_hub_kind_fd_still_install(self) -> None:
        server = _make_server()
        identify(server, 10, name="lux-mcp", hub_id=_HUB)

        feed(server, 10, _FILE_MENU)

        assert len(server._menus.agent_menus) == 1

    def test_agent_menus_from_a_test_kind_fd_still_install(self) -> None:
        server = _make_server()
        identify(server, 10, kind="test", name="probe")

        feed(server, 10, _FILE_MENU)

        assert len(server._menus.agent_menus) == 1

    def test_callback_menus_from_an_unidentified_fd_are_rejected(self) -> None:
        server = _make_server()
        admit(server, 10)

        feed(server, 10, _PROJECTS_MENU)

        assert server._menus.callback_menus == ()

    def test_callback_menus_from_a_hub_kind_fd_still_install(self) -> None:
        server = _make_server()
        identify(server, 10, name="lux-mcp", hub_id=_HUB)

        feed(server, 10, _PROJECTS_MENU)

        assert len(server._menus.callback_menus) == 1

    def test_theme_from_an_unidentified_fd_is_rejected(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A refused sender leaves the Display in the theme it wears."""
        server = _make_server()
        admit(server, 10)

        with caplog.at_level("WARNING"):
            feed(server, 10, ThemeMessage(theme="light"))

        assert server._settings.current_theme == "dark"

    def test_theme_from_a_hub_kind_fd_still_applies(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(ImGuiStyleWriter, "write", MagicMock())
        server = _make_server()
        identify(server, 10, name="lux-mcp", hub_id=_HUB)

        feed(server, 10, ThemeMessage(theme="light"))

        assert server._settings.current_theme == "light"

    def test_the_unidentified_menu_rejection_surfaces_via_list_errors(self) -> None:
        server = _make_server()
        admit(server, 10)

        feed(server, 10, _FILE_MENU)

        assert any("unidentified" in m and "MenuMessage" in m for m in _errors(server))


class TestClientDisconnectRetiresHubMenus:
    """A departed Hub's menus are retired by the Hub that owned them."""

    def test_a_disconnecting_hubs_agent_and_callback_menus_are_removed(self) -> None:
        server = _make_server()
        identify(server, 10, name="lux-mcp", hub_id=_HUB)
        feed(server, 10, _FILE_MENU)
        feed(server, 10, _PROJECTS_MENU)
        assert len(server._menus.agent_menus) > 0
        assert len(server._menus.callback_menus) > 0

        depart(server, 10)

        assert len(server._menus.agent_menus) == 0
        assert len(server._menus.callback_menus) == 0


class TestRestartedHubLeavesOneProjectsMenu:
    """A Hub that restarts under a new pid never leaves its old menu behind."""

    @staticmethod
    def _connect(server: RenderLoop, fd: int, pid: int) -> int:
        identify(server, fd, name="lux-mcp", hub_id=HubId("pembroke", pid))
        feed(server, fd, _PROJECTS_MENU)
        return fd

    def test_the_old_hubs_menu_goes_when_it_disconnects_after_the_new_one_connects(
        self,
    ) -> None:
        server = _make_server()
        old = self._connect(server, 10, 100)
        self._connect(server, 11, 200)

        depart(server, old)

        assert len(server._menus.callback_menus) == 1

    def test_the_old_hubs_menu_goes_when_it_disconnects_before_the_new_one_connects(
        self,
    ) -> None:
        server = _make_server()
        old = self._connect(server, 10, 100)
        depart(server, old)
        self._connect(server, 11, 200)

        assert len(server._menus.callback_menus) == 1


class TestOnlyHubsCountAsHubs:
    """The Hub rung of a title appears only when two real Hubs are connected."""

    @staticmethod
    def _identify(
        server: RenderLoop, fd: int, kind: Literal["hub", "test"], hub_id: HubId
    ) -> int:
        identify(server, fd, kind=kind, name="probe", hub_id=hub_id)
        return fd

    def test_a_test_connection_beside_one_hub_does_not_make_two_hubs(self) -> None:
        server = _make_server()
        self._identify(server, 10, "hub", HubId("pembroke", 100))
        self._identify(server, 11, "test", HubId.stub())

        assert not server._addressing._book.hub_ambiguous()

    def test_a_restarted_hub_is_one_hub(self) -> None:
        server = _make_server()
        old = self._identify(server, 10, "hub", HubId("pembroke", 100))
        self._identify(server, 11, "hub", HubId("pembroke", 200))
        depart(server, old)

        assert not server._addressing._book.hub_ambiguous()


class TestTheQueriesTheLoopRegisters:
    """The reports owned by the menus answer through the router."""

    def test_list_menus_is_answered_from_the_menus_the_display_holds(self) -> None:
        server = _make_server()

        response = server.query_router.handle_query("list_menus", None)

        assert response.error is None
        assert response.result == server._menus.inventory_report()


class TestTheRunnerCallbacksAreBound:
    def test_the_capture_hooks_are_the_turns_before_and_after_swap(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        # The frame-turn ordering test drives before_swap/after_swap by hand; this
        # proves the native runner is handed those exact bound methods, so the
        # capture hook is not a method nothing ever calls.
        from typing import Any

        from imgui_bundle import immapp

        captured: list[Any] = []  # runner params: imgui_bundle ships no stubs

        def fake_run(params: Any, _addons: Any) -> None:  # untyped third party
            captured.append(params)

        # Building the runner parameters must not start GLFW in the test process.
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.setattr(MonitorWorkArea, "all_monitors", classmethod(lambda _c: ()))
        monkeypatch.setattr(MonitorWorkArea, "primary", MonitorWorkArea.unknown)
        monkeypatch.setattr(immapp, "run", fake_run)
        loop = RenderLoop("/tmp/test-lux-runner.sock")

        loop.run()

        (params,) = captured
        turn = loop._turn
        assert params.callbacks.before_swap == turn.before_swap
        assert params.callbacks.after_swap == turn.after_swap
