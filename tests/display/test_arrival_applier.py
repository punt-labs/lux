"""ArrivalApplier: what the render thread does with what the connection hands it."""

from __future__ import annotations

from typing import TYPE_CHECKING, get_args
from unittest.mock import MagicMock

import pytest

from punt_lux.display import RenderLoop
from punt_lux.display.arrival_applier import ArrivalApplier
from punt_lux.display.connection.arrivals import (
    Arrival,
    CallbackMenusArrived,
    ClientDeparted,
    ClientIdentified,
    ConnectionsFailed,
    ManifestArrived,
    MenusArrived,
    QueryAsked,
    SceneArrived,
    ThemeArrived,
)
from punt_lux.display.connection.client_generation import ClientGeneration
from punt_lux.display.connection.delivery_report import DeliveryReport
from punt_lux.display.connection.link_arrivals import (
    TerminalDown,
    TerminalFrames,
    TerminalUp,
)
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model import (
    CallbackMenuMessage,
    MenuMessage,
    QueryRequest,
    SceneMessage,
    TextElement,
    ThemeMessage,
)
from punt_lux.wire.model.identity import HubId

if TYPE_CHECKING:
    from collections.abc import Callable

_HUB_A = HubId("hub-a.invalid", 1)
_HUB_B = HubId("hub-b.invalid", 2)
_HUB_C = HubId("hub-c.invalid", 3)
_GEN = ClientGeneration(7)


def _scene(scene_id: str, frame_id: str | None = None) -> SceneMessage:
    # A non-empty push: an empty one is a removal, not a scene.
    return SceneMessage(
        id=scene_id,
        elements=[TextElement(id=f"{scene_id}-t", content="x")],
        frame_id=frame_id if frame_id is not None else scene_id,
    )


class _Parts:
    """An applier over doubles, so each arrival's one effect shows by its call."""

    def __init__(self, install: Callable[[SceneArrived], None] | None = None) -> None:
        self.scenes = MagicMock()
        self.menus = MagicMock()
        self.settings = MagicMock()
        self.addressing = MagicMock()
        self.queries = MagicMock()
        self.delivery = MagicMock()
        self.pending = MagicMock()
        self.lifecycle = MagicMock()
        self.install = MagicMock(side_effect=install)
        self.errors: list[tuple[str, str, str]] = []
        self.applier = ArrivalApplier(
            scenes=self.scenes,
            menus=self.menus,
            settings=self.settings,
            addressing=self.addressing,
            queries=self.queries,
            delivery=self.delivery,
            pending=self.pending,
            lifecycle=self.lifecycle,
            install=self.install,
            record_error=lambda sev, msg, ctx: self.errors.append((sev, msg, ctx)),
        )


class TestEveryArrivalHasAnApplier:
    def test_the_registered_kinds_are_exactly_the_arrival_union(self) -> None:
        dispatch = ArrivalApplier.__dict__["apply"]
        registered = set(dispatch.dispatcher.registry) - {object}

        terminal = {TerminalUp, TerminalFrames, TerminalDown}
        assert registered == set(get_args(Arrival.__value__)) - terminal

    def test_an_arrival_of_no_known_kind_is_a_programmer_error(self) -> None:
        parts = _Parts()

        with pytest.raises(ProgrammerError, match="no applier for str"):
            parts.applier.apply("not an arrival")


class TestWhereEachArrivalGoes:
    def test_a_scene_is_installed(self) -> None:
        parts = _Parts()
        arrival = SceneArrived(_GEN, _HUB_A, _scene("s1"), 1.0)

        parts.applier.apply(arrival)

        parts.install.assert_called_once_with(arrival)

    def test_menus_replace_that_hubs_agent_menus(self) -> None:
        parts = _Parts()
        message = MenuMessage(menus=[])

        parts.applier.apply(MenusArrived(_HUB_A, message))

        parts.menus.replace_agent_menus.assert_called_once_with(message.menus, _HUB_A)

    def test_callback_menus_replace_that_hubs_callback_menus(self) -> None:
        parts = _Parts()
        message = CallbackMenuMessage(submenus=[])

        parts.applier.apply(CallbackMenusArrived(_HUB_A, message))

        parts.menus.replace_callback_menus.assert_called_once_with(
            message.submenus, _HUB_A
        )

    def test_a_theme_is_applied_to_the_window_settings(self) -> None:
        parts = _Parts()
        message = ThemeMessage(theme="light")

        parts.applier.apply(ThemeArrived(_HUB_A, message))

        parts.settings.apply_theme.assert_called_once_with("light")

    def test_a_peer_that_identified_is_noted_for_addressing(self) -> None:
        parts = _Parts()

        parts.applier.apply(ClientIdentified(_GEN, _HUB_A))

        parts.addressing.note_connection.assert_called_once_with(_HUB_A, str(_GEN))

    def test_a_hubs_instance_id_is_noted_for_its_restart(self) -> None:
        parts = _Parts()

        parts.applier.apply(ClientIdentified(_GEN, _HUB_A, "an-id"))

        instances = parts.scenes.departure.sweep.instances
        instances.note.assert_called_once_with(_HUB_A, "an-id")

    def test_a_question_is_answered_by_the_queries(self) -> None:
        parts = _Parts()
        request = QueryRequest(method="list_scenes")

        parts.applier.apply(QueryAsked(_GEN, request))

        parts.queries.answer.assert_called_once_with(request, _GEN)

    def test_a_connection_failure_goes_to_the_process_lifecycle(self) -> None:
        parts = _Parts()
        error = RuntimeError("selector died")

        parts.applier.apply(ConnectionsFailed(error))

        parts.lifecycle.connections_failed.assert_called_once_with(error)


class TestADeparture:
    def test_the_clients_scenes_pass_to_the_orphan_generation(self) -> None:
        parts = _Parts()

        parts.applier.apply(ClientDeparted(_GEN, _HUB_A))

        parts.scenes.reassign_scenes_of.assert_called_once_with(
            _GEN.value, ClientGeneration.orphan().value
        )

    def test_a_departed_hub_retires_its_menu_and_its_address(self) -> None:
        parts = _Parts()

        parts.applier.apply(ClientDeparted(_GEN, _HUB_A))

        parts.menus.forget_hub.assert_called_once_with(_HUB_A)
        parts.addressing.forget_connection.assert_called_once_with(_HUB_A, str(_GEN))

    def test_a_client_that_left_before_identifying_retires_no_hub(self) -> None:
        parts = _Parts()

        parts.applier.apply(ClientDeparted(_GEN, None))

        parts.menus.forget_hub.assert_not_called()
        parts.addressing.forget_connection.assert_not_called()


class TestTheInstallBoundary:
    def test_a_scene_that_fails_to_install_is_recorded_and_the_display_goes_on(
        self,
    ) -> None:
        def boom(_arrival: SceneArrived) -> None:
            msg = "bad element"
            raise ValueError(msg)

        parts = _Parts(install=boom)

        parts.applier.apply(SceneArrived(_GEN, _HUB_A, _scene("s1"), 1.0))

        assert parts.errors == [("error", "bad element", "scene:s1")]

    def test_a_programmer_error_during_install_is_not_swallowed(self) -> None:
        def bug(_arrival: SceneArrived) -> None:
            msg = "a bug"
            raise ProgrammerError(msg)

        parts = _Parts(install=bug)

        with pytest.raises(ProgrammerError):
            parts.applier.apply(SceneArrived(_GEN, _HUB_A, _scene("s1"), 1.0))


class TestADeliveryReport:
    def test_an_empty_report_settles_nothing_and_compensates_nothing(self) -> None:
        loop = RenderLoop("/tmp/test-lux-arrivals.sock")

        loop._intake.apply(DeliveryReport(()))

        assert loop._intake.handoff.outbox.drain() == ()


def _manifest(
    loop: RenderLoop, hub: HubId, scene_ids: frozenset[str], *live: HubId
) -> None:
    """Apply a manifest from ``hub``; the hubs connected at the time are ``live``."""
    loop._intake.apply(ManifestArrived(hub, scene_ids, frozenset({hub, *live})))


class TestAManifestPurgesWhatItOmits:
    """A manifest is authoritative for its own Hub: it disowns every omitted scene."""

    @staticmethod
    def _loop() -> RenderLoop:
        return RenderLoop("/tmp/test-lux-arrivals.sock")

    def test_a_scene_outside_the_manifest_is_purged(self) -> None:
        loop = self._loop()
        loop._scenes.handle_framed_scene(_scene("s1", "f1"), 10, _HUB_A)

        _manifest(loop, _HUB_A, frozenset())

        assert loop._scenes.resolve_scene("s1") is None
        assert "f1" not in loop._scenes.frames  # the pass emptied it: the husk goes too

    def test_a_purge_that_leaves_the_frame_occupied_forgets_the_departed_owner(
        self,
    ) -> None:
        loop = self._loop()
        for scene_id in ("s1", "s2"):
            loop._scenes.handle_framed_scene(
                SceneMessage(
                    id=scene_id,
                    elements=[TextElement(id=f"{scene_id}-t", content="x")],
                    frame_id="f1",
                    frame_owner_facts=(("Client", "departed"),),
                ),
                10,
                _HUB_A,
            )

        _manifest(loop, _HUB_A, frozenset({"s2"}))

        assert loop._scenes.owner_facts_for("f1") is None

    def test_a_scene_in_the_manifest_survives(self) -> None:
        loop = self._loop()
        loop._scenes.handle_framed_scene(_scene("s1", "f1"), 10, _HUB_A)

        _manifest(loop, _HUB_A, frozenset({"s1"}))

        assert loop._scenes.resolve_scene("s1") is not None
        assert "f1" in loop._scenes.frames

    def test_an_empty_manifest_purges_the_senders_own_scene_too(self) -> None:
        """A scene surviving only because it shares the sender's connection would
        undermine the manifest's authority."""
        loop = self._loop()
        loop._scenes.handle_framed_scene(_scene("s1", "f1"), 20, _HUB_A)

        _manifest(loop, _HUB_A, frozenset())

        assert loop._scenes.resolve_scene("s1") is None
        assert "f1" not in loop._scenes.frames

    def test_a_still_live_different_hubs_scene_is_never_purged(self) -> None:
        """Hub A's manifest never disowns Hub B's, even sharing a local scene id,
        while Hub B is still connected."""
        loop = self._loop()
        loop._scenes.handle_framed_scene(_scene("s1", "fA"), 10, _HUB_A)
        loop._scenes.handle_framed_scene(_scene("s1", "fB"), 11, _HUB_B)

        _manifest(loop, _HUB_A, frozenset(), _HUB_B)

        assert loop._scenes.resolve_scene("s1") is not None  # Hub B's survives
        assert "fB" in loop._scenes.frames
        assert "fA" not in loop._scenes.frames  # Hub A's own was purged

    def test_own_purge_live_survival_and_orphan_sweep_compose(self) -> None:
        """A's omitted scene is purged, live B's survives, and C's -- never
        connected here, an orphan -- is swept."""
        loop = self._loop()
        loop._scenes.handle_framed_scene(_scene("s1", "fA"), 10, _HUB_A)
        loop._scenes.handle_framed_scene(_scene("s1", "fB"), 11, _HUB_B)
        loop._scenes.handle_framed_scene(_scene("s1", "fC"), 12, _HUB_C)

        _manifest(loop, _HUB_A, frozenset(), _HUB_B)

        assert "fA" not in loop._scenes.frames
        assert "fB" in loop._scenes.frames
        assert "fC" not in loop._scenes.frames

    def test_a_mixed_frame_only_loses_its_ghost_scene(self) -> None:
        loop = self._loop()
        loop._scenes.handle_framed_scene(_scene("s1", "f1"), 10, _HUB_A)
        loop._scenes.handle_framed_scene(_scene("s2", "f1"), 10, _HUB_A)

        _manifest(loop, _HUB_A, frozenset({"s1"}))

        assert loop._scenes.resolve_scene("s1") is not None
        assert loop._scenes.resolve_scene("s2") is None
