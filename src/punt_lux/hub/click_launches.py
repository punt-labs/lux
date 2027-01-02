"""Bind a Display menu click to one show by its listening client."""

from __future__ import annotations

import re
import secrets
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.show_answered_error import ExpiredLaunchError
from punt_lux.hub.window_rights import WindowRights
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.callback_ports import CallbackListener
    from punt_lux.hub.client_session import ClientSession
    from punt_lux.hub.frame_lifecycle import FrameLifecycle
    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.hub.owner_ends import UserClose
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.ids import SceneId
    from punt_lux.wire.model.scene_presentation import ScenePresentation
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.model.session_callback import CallbackInvocation, SessionCallback


@dataclass(frozen=True, slots=True)
class _Window:
    """A named menu command addresses one showing, even across a close."""

    frame: str
    generation: FrameGeneration
    has_content: bool

    @classmethod
    def showing(cls, frames: FrameLifecycle, name: str) -> Self:
        return cls(name, frames.generation_of(name), frames.has_content(name))

    @classmethod
    def target(cls, frames: FrameLifecycle, name: str) -> tuple[Self, UserClose | None]:
        """Wait for a pending user close to empty this generation, if any."""
        window = cls.showing(frames, name)
        close = frames.pending_close(name) if window.has_content else None
        if close is None or close.request.generation != window.generation:
            return window, None
        # The first successful show advances the generation and invalidates
        # every other click waiting for this close.
        return cls(name, window.generation, has_content=False), close


@dataclass(frozen=True, slots=True)
class _Click:
    owner: ConnectionId
    listener: CallbackListener
    callback: SessionCallback
    window: _Window | None
    room: str
    deadline: float
    close: UserClose | None

    def matches(self, owner: ConnectionId, client: ClientSession, now: float) -> bool:
        return (
            self.owner == owner
            and client.held_by(self.listener)
            and self.callback in client.callbacks
            and now < self.deadline
            and (self.close is None or not self.close.cancelled)
        )

    def addresses(self, frame: str, frames: FrameLifecycle) -> bool:
        if self.window is None:
            return not frames.has_content(frame)
        return self.window == _Window.showing(frames, frame)

    def deliverable(self, frames: FrameLifecycle) -> bool:
        """Allow the owner to queue a callback while the old window closes."""
        return (
            self.window is None
            or self.addresses(self.window.frame, frames)
            or (
                self.close is not None
                and self.close is frames.pending_close(self.window.frame)
            )
        )


@dataclass(frozen=True, slots=True)
class _Binding:
    """The precise target admitted before decoding elements."""

    owner: ConnectionId
    listener: CallbackListener = field(compare=False, repr=False)
    window: _Window
    scene: SceneId
    key: str = field(repr=False)

    def unchanged(self, other: _Binding | None) -> bool:
        return other is not None and self.listener is other.listener and self == other


@final
@dataclass(slots=True, eq=False)
class WindowPermit:
    """One window installation. This cannot authorize a Room read or a patch."""

    _store: HubDisplay
    _binding: _Binding
    _pending: bool = True

    def take(self, scope: Scope, frame_id: str, scene_id: SceneId) -> bool:
        """Recheck once. The caller holds the store lock through installation."""
        with self._store.write_lock():
            if not self._pending:
                return False
            self._pending = False
            current = self._store.launches.binding(scope, frame_id, scene_id)
            return self._binding.unchanged(current)


@final
class ClickLaunches:
    """Issue opaque handles. Never infer a launch from the client's next write."""

    _pending: OrderedDict[str, _Click]
    _clients: HubClientRegistry
    _store: HubDisplay
    _clock: Callable[[], float]
    __slots__ = ("_clients", "_clock", "_pending", "_store")

    def __new__(
        cls, store: HubDisplay, clients: HubClientRegistry, clock: Callable[[], float]
    ) -> Self:
        self = super().__new__(cls)
        self._clients, self._store, self._clock = clients, store, clock
        self._pending = OrderedDict()
        return self

    def invalidate(self) -> None:
        """Revoke all pending launches when the layout authority is replaced."""
        self._pending.clear()

    def issue(
        self, owner: ConnectionId, room: str, callback_id: str, *, received_on: str = ""
    ) -> str:
        """Give a live session one minute to show the window it was asked for."""
        with self._store.write_lock():
            client = self._clients.live_sessions().get(owner)
            if (
                client is None
                or client.listener is None
                or not self._store.rooms.accepts(received_on)
                or not re.fullmatch("[0-9a-f]{32}", room)
            ):
                return ""
            callback = next((c for c in client.callbacks if c.id == callback_id), None)
            if callback is None:
                return ""
            window = None
            close = None
            if callback.frame_id:
                name = ConnectionScopedId.compose(owner, callback.frame_id)
                window, close = _Window.target(self._store.frames, name)
            key = secrets.token_urlsafe(32)
            self._pending[key] = _Click(
                owner,
                client.listener,
                callback,
                window,
                room,
                self._clock() + 60,
                close,
            )
            if len(self._pending) > 1024:
                self._pending.popitem(last=False)
            return key

    def _active(self, owner: ConnectionId, key: str) -> _Click | None:
        """Resolve the same listener at delivery and again at installation."""
        client = self._clients.live_sessions().get(owner)
        click = self._pending.get(key)
        if client and click and click.matches(owner, client, self._clock()):
            return click
        return None

    def delivers(self, invocation: CallbackInvocation) -> bool:
        """Recheck a specific launch before routing, draining and socket delivery."""
        with self._store.write_lock():
            click = self._active(invocation.connection_id, invocation.launch)
            if click is None or click.callback.id != invocation.callback_id:
                return False
            return click.deliverable(self._store.frames)

    def place(
        self, scope: Scope, scene_id: SceneId, presentation: ScenePresentation
    ) -> ScenePresentation:
        """Choose the first room only once. A refresh follows the user's last move.

        Raises:
            ExpiredLaunchError: the supplied handle is unusable by this session.
        """
        frame_id = presentation.frame_id
        target = self._consume(scope, frame_id, scene_id)
        if target and not self._store.frames.has_content(frame_id):
            return presentation.in_room(target, seat=True)
        return presentation.in_room(
            self._store.rooms.initial(scope, frame_id), seat=False
        )

    def _consume(self, scope: Scope, frame_id: str, scene_id: SceneId) -> str:
        if not scope.launch:
            return scope.provider_room
        if scope.provider_room or not self.permits(scope, frame_id, scene_id):
            raise ExpiredLaunchError
        return self._pending.pop(scope.launch).room

    def permits(self, scope: Scope, frame_id: str, scene_id: SceneId) -> bool:
        """Check the pending click without consuming it or granting read access."""
        with self._store.write_lock():
            click = self._active(scope.connection_id, scope.launch)
            if not scope.is_contact or click is None:
                return False
            return (
                self._owns(scope, frame_id, scene_id)
                and click.addresses(frame_id, self._store.frames)
                and self._target(frame_id, scene_id)
            )

    def admit(
        self, scope: Scope, frame_id: str, scene_id: SceneId
    ) -> WindowPermit | None:
        """Bind a click or maintenance show to its fully scoped scene and frame."""
        bound = self.binding(scope, frame_id, scene_id)
        return WindowPermit(self._store, bound) if bound is not None else None

    def binding(
        self, scope: Scope, frame_id: str, scene_id: SceneId
    ) -> _Binding | None:
        """Capture the live listener and showing together under the store lock."""
        with self._store.write_lock():
            if not WindowRights(self._store, scope).service_show(scene_id):
                return None
            check = self.permits if scope.launch else self.maintains
            if not check(scope, frame_id, scene_id):
                return None
            client = self._clients.session_of(scope.connection_id)
            if client is None or client.listener is None:
                return None
            window = _Window.showing(self._store.frames, frame_id)
            return _Binding(
                scope.connection_id, client.listener, window, scene_id, scope.launch
            )

    @staticmethod
    def _owns(scope: Scope, frame_id: str, scene_id: SceneId) -> bool:
        try:
            return all(
                ConnectionScopedId.from_composed(name).connection_id
                == scope.connection_id
                for name in (frame_id, str(scene_id))
            )
        except ValueError:
            return False

    def _target(self, frame_id: str, scene_id: SceneId) -> bool:
        frames = self._store.frames
        if self._store.scene_roots(scene_id):
            held = frames.presentation_for(scene_id)
            return held.frame_id == frame_id and held.launch_seat
        return not frames.has_content(frame_id)

    def maintains(self, scope: Scope, frame_id: str, scene_id: SceneId) -> bool:
        """Allow an owner to refresh only its live writer scene, even docked."""
        with self._store.write_lock():
            client = self._clients.live_sessions().get(scope.connection_id)
            return bool(
                scope.is_contact
                and not scope.launch
                and client
                and client.listener
                and self._owns(scope, frame_id, scene_id)
                and self._store.scene_roots(scene_id)
                and self._target(frame_id, scene_id)
            )
