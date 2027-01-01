"""Keep Room decisions local while a notification waits for its writer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, final, runtime_checkable

from punt_lux.wire.model.messages.listen import CallbackFrame
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.terminal_origin import TerminalOrigin

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.hub.launched_controls import ControlSource, LaunchedControls
    from punt_lux.kernel.client_host import ClientHost
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.messages.listen import ServerFrame
    from punt_lux.wire.model.session_callback import CallbackInvocation


@runtime_checkable
class LaunchChecks(Protocol):
    """Check the Hub's pending, window-scoped launch."""

    def delivers(self, invocation: CallbackInvocation) -> bool: ...


@dataclass(frozen=True, slots=True)
class LaunchVisit:
    """Carry only the click, never a general Room binding."""

    source: LaunchChecks
    invocation: CallbackInvocation
    provider: DeliveryVisit | None

    def current(self) -> bool:
        """Check the listener and the frame again before each handoff."""
        return self.source.delivers(self.invocation) and (
            self.provider is None or self.provider.current()
        )


class Visits(Protocol):
    """The current stay of a caller, read atomically by the placement authority."""

    def controls_for(self, scope: Scope) -> LaunchedControls | None:
        """Bind an unplaced app's subscriptions to the current listener."""
        ...

    def visit_for(self, scope: Scope) -> tuple[str, int] | None:
        """Return a fresh revision on every departure, including disconnect."""
        ...

    def event_visit(self, scope: Scope, scene: str) -> tuple[str, int] | None:
        """Resolve a notification and its source panel in one transaction."""
        ...


@final
@dataclass(frozen=True, slots=True)
class RoomBinding:
    """A registration stays in its original Room; each click gets a fresh visit."""

    source: Visits
    scope: Scope
    room: str | None
    terminal_launcher: bool = False
    controls: LaunchedControls | None = None

    @classmethod
    def register(cls, source: Visits, scope: Scope) -> RoomBinding:
        """Remember where the caller registered, without granting membership."""
        visit = source.visit_for(scope)
        return cls(source, scope, visit[0] if visit else None)

    @classmethod
    def listener(
        cls,
        source: Visits,
        connection: ConnectionId,
        host: ClientHost,
        headers: Mapping[str, str],
        *,
        files_session: str = "",
    ) -> RoomBinding:
        """Resolve the listener using the same origin as the REST connection."""
        scope = (
            Scope.observed(connection, host)
            .from_provider(files_session)
            .from_terminal(TerminalOrigin.from_headers(headers))
        )
        binding = cls.register(source, scope)
        if binding.room or files_session:
            return binding
        return cls(source, scope, None, controls=source.controls_for(scope))

    def control(self, payload: Mapping[str, object]) -> DeliveryVisit | None:
        """Use the actual control firing now, independent of any declared scene."""
        if self.controls is None:
            return None
        source = self.controls.source(payload)
        if source is None:
            return None
        stamp = self.controls.visit(source)
        return DeliveryVisit(self, stamp, "", source) if stamp else None

    def admit(self, scene: str = "") -> DeliveryVisit | None:
        """Allow fresh work after return but never follow a caller to another Room."""
        visit = self.source.event_visit(self.scope, scene)
        if visit is None or (not self.scope.files_session and visit[0] != self.room):
            return None
        return DeliveryVisit(self, visit, scene)

    def callback(
        self, invocation: CallbackInvocation
    ) -> LaunchVisit | DeliveryVisit | None:
        """Route only a Hub-issued launch outside the ordinary visit path."""
        if not invocation.launch:
            return self.admit()
        if not isinstance(self.source, LaunchChecks):
            return None
        provider = self.admit() if self.scope.files_session else None
        if self.scope.files_session and provider is None:
            return None
        visit = LaunchVisit(self.source, invocation, provider)
        return visit if visit.current() else None


@final
@dataclass(frozen=True, slots=True)
class DeliveryVisit:
    """A queued notification belongs to one uninterrupted stay."""

    binding: RoomBinding
    stamp: tuple[str, int]
    scene: str
    control: ControlSource | None = None

    def current(self) -> bool:
        """Recheck at drain and again immediately before the socket write."""
        if self.control is not None:
            controls = self.binding.controls
            return controls is not None and controls.visit(self.control) == self.stamp
        return (
            self.binding.source.event_visit(self.binding.scope, self.scene)
            == self.stamp
        )

    def defer(self, frame: ServerFrame) -> DeferredFrame:
        """Carry the decision to the socket writer."""
        return DeferredFrame(frame, self)


@final
@dataclass(frozen=True, slots=True)
class HeldCallback:
    """Carry the decision with the click across both queues."""

    invocation: CallbackInvocation
    visit: DeliveryVisit | LaunchVisit | None

    def frame(self) -> CallbackFrame | DeferredFrame:
        """Keep the delivery decision attached to the queued frame."""
        frame = CallbackFrame(
            callback_id=self.invocation.callback_id, launch=self.invocation.launch
        )
        return DeferredFrame(frame, self.visit) if self.visit else frame

    def current(self) -> bool:
        """Recheck the visit when the router has a placement authority."""
        return self.visit is None or self.visit.current()


@final
@dataclass(frozen=True, slots=True)
class DeferredFrame:
    """Local-only metadata around a frame, removed before serialization."""

    frame: ServerFrame
    visit: DeliveryVisit | LaunchVisit

    def resolve(self) -> ServerFrame | None:
        """Discard the payload if its recipient has left since enqueue."""
        return self.frame if self.visit.current() else None
