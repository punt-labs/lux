"""InProcessLoop — the in-process Hub<->Display boundary rig.

Wires the production Display receive/wrap/emit logic (a windowless
``RenderLoop``) to the production Hub dispatch across the shipped
``InMemoryConnection`` duplex — the same ``Connection`` interface
``LineSocket`` implements, so the boundary is crossed through the real
abstraction, not around it. No socket, no subprocess, no GPU.

The rig owns exactly one genuinely new piece of wiring the design flags:
the queued interaction the Display's outbox ``emit`` produces is drained
and shipped over the ``InMemoryConnection`` (instead of the
``SocketListener`` client fds), then read back on the Hub end and handed to
the production ``HubInteractionDispatch.dispatch``. Everything
else — the wrap, the emit point, the Hub dispatch, the real handler,
``hub.publish``, the inbox — runs for real.

Interactions originate at the Display replica's own ``Element.fire`` — the
exact call ``ButtonRenderer.render`` makes on a real click — so the
``RemoteEventHandlerInvocation`` that crosses the wire is byte-identical
to a real click's by construction, not reconstructed. The only omitted
step is the GLFW pixel hit-test.
"""

from __future__ import annotations

import tempfile
from contextlib import ExitStack
from pathlib import Path
from typing import TYPE_CHECKING, Self, cast

from punt_lux.display.render_loop import RenderLoop
from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.hub import hub_display, hub_lifecycle
from punt_lux.hub.hub_interaction_dispatch import HubInteractionDispatch
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.element_abc import Element as AbcElement
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.identity import HubId, HubScopedKey
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.in_memory_connection import InMemoryConnection
from punt_lux.wire.model.messages import message_from_dict, message_to_dict
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation
from punt_lux.wire.model.renderers.raising import RaisingRendererFactory
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from tests.display.test_frame_origin_rooms import _Imgui

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from punt_lux.wire.model import Element as WireElement
    from punt_lux.wire.model.element import Element as DomainElement

__all__ = ["InProcessLoop", "SyncReplicator"]

# A synthetic owner fd for framed installs: the windowless rig has no socket, so
# it stands in for the fileno the production Display passes to the frame book.
_RIG_OWNER_FD = 0


class InProcessLoop:
    """One windowless Display replica wired to the Hub over InMemoryConnection.

    Construct via ``InProcessLoop.start()``; tear down via ``close()``.
    The rig plays the Hub's Display-push leg (``push_scene``) and the
    Display's outbound-interaction leg (``cross``), leaving the Hub
    dispatch, handlers, pub-sub, and inbox to the production singletons.
    """

    _server: RenderLoop
    _display_conn: InMemoryConnection
    _hub_conn: InMemoryConnection
    _hub_reader: Iterator[dict[str, object]]
    _scene_id: str
    _tmpdir: tempfile.TemporaryDirectory[str]
    _cleanup: ExitStack
    _origin: TerminalOrigin

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        # Owned for the rig's lifetime; close() removes it so repeated runs
        # leave no /tmp/lux-* behind.
        self._tmpdir = tempfile.TemporaryDirectory(prefix="lux-")
        self._server = RenderLoop(
            socket_path=str(Path(self._tmpdir.name) / "display.sock")
        )
        self._server._tiles.keep(
            self._server._intake.handoff.log.record_error,
            RoomsFile(Path(self._tmpdir.name) / "rooms.json"),
        )
        # Display end sends interactions; Hub end reads and dispatches them.
        self._display_conn, self._hub_conn = InMemoryConnection.paired()
        self._hub_reader = self._hub_conn.iter_lines()
        self._scene_id = ""
        self._cleanup = ExitStack()
        self._origin = TerminalOrigin.none()
        return self

    def terminal(self, session: str = "0a1b2c3d.1") -> TerminalOrigin:
        """Place one shared terminal through the Display before clients arrive."""
        if self._origin:
            assert self._origin.session == session
            return self._origin
        daemon = ClientIdentity.terminal_daemon(30)
        owner = daemon.connection_id
        scope = Scope.in_process(owner)
        sid = SceneId(ConnectionScopedId.compose(owner, f"terminal-{session}"))
        assert not hub_display.scene_roots(sid)
        hub_lifecycle.identify(owner, daemon, UNOBSERVED)
        self._cleanup.callback(hub_lifecycle.depart, owner)
        hub_display.show_scene(
            scope,
            sid,
            [TerminalElement(id="shell", session=session)],
            ScenePresentation(frame_id=sid),
        )
        self._cleanup.callback(hub_display.frames.forget, sid)
        self._cleanup.callback(hub_display.replace_scene, scope, sid, [])
        SyncReplicator(self).mark_dirty(sid)
        self._server._tiles.begin_pass(
            self._server._scenes.on_screen_frames(), _Imgui(), theme=LuxTheme.dark()
        )
        (report,) = self.cross()
        assert report.action == "room_placement" and report.element_id == sid
        assert not hub_display.rooms.frame_room(sid)
        self._server._tiles.save()
        self._server._tiles.begin_pass(
            self._server._scenes.on_screen_frames(), _Imgui(), theme=LuxTheme.dark()
        )
        (confirmed,) = self.cross()
        assert confirmed.action == "room_placement" and confirmed.element_id == sid
        assert hub_display.rooms.frame_room(sid)
        self._origin = TerminalOrigin(session)
        return self._origin

    @classmethod
    def start(cls) -> Self:
        """Return a started rig — the constructor does all the wiring."""
        return cls()

    @property
    def repush_client(self) -> _HubRepushClient:
        """Return the client double the Hub re-push resolves to.

        ``HubInteractionDispatch.dispatch`` re-pushes the mutated scene through
        the registered Display ask port; the conftest points ``get`` at this
        double so the handler-driven re-push lands in the same replica the
        agent's own ``update`` re-pushes to — hermetic, no socket.
        """
        return _HubRepushClient(self)

    def push_scene(self, scene_id: str, roots: Sequence[DomainElement]) -> None:
        """Install a full scene replica into the windowless Display.

        Mirrors ``RenderLoop._handle_scene`` minus the socket ack: the
        authoritative roots cross the real ``SceneMessage`` wire codec
        (each ABC element as its per-kind JSON) to produce a separate replica
        graph, whose handlers are re-wrapped for remote dispatch through the
        Display's outbox ``emit``.
        """
        # Every concrete kind satisfies both the domain Protocol and the
        # protocol wire union; the cast bridges the two names at the codec seam.
        wire_roots = cast("list[WireElement]", list(roots))
        # Frame the scene by its own id — the Hub's default synthesis for a scene
        # whose caller named no frame — so the replica installs through the single
        # always-framed path the production Display uses.
        self.push_framed(
            SceneMessage(id=scene_id, elements=wire_roots, frame_id=scene_id)
        )

    def push_framed(self, outbound: SceneMessage) -> None:
        """Install a scene message into the windowless Display, frame fields intact.

        What the Hub's replicator sends: the message crosses the real wire codec
        to produce a separate replica graph, whose handlers are re-wrapped for
        remote dispatch through the Display's outbox ``emit``. An empty message
        blanks its frame, as in production.
        """
        scene_id = outbound.id
        self._scene_id = scene_id
        replica = message_from_dict(message_to_dict(outbound))
        assert isinstance(replica, SceneMessage)
        self._server._wrap_abc_elements(replica)
        # The wrap rebinds the Display's real ImGui factory; the rig never
        # renders, so re-bind the fail-loud sentinel to make "no render call"
        # a proven property — an accidental render() raises rather than passes.
        for elem in replica.elements:
            elem.bind_renderer_factory(RaisingRendererFactory())
        self._server._scenes.handle_framed_scene(replica, _RIG_OWNER_FD)
        # Render would set this before any click; the rig sets it so a
        # subsequently-fired interaction stamps the right scene_id.
        self._server._outbox.painting(HubScopedKey(HubId.stub(), scene_id))

    def holds_frame(self, frame_id: str) -> bool:
        """Return whether the Display replica holds a window for ``frame_id``."""
        return self._server._scenes.frame(frame_id) is not None

    def close_offered(self, frame_id: str) -> bool:
        """Return whether the replica's frame offers a close button."""
        frame = self._server._scenes.frame(frame_id)
        return frame is not None and frame.end_button.offered

    def press_close(self, frame_id: str) -> None:
        """Press the frame's close button the way the render loop does.

        The render loop emits the invocation the frame's own ``FrameEndButton``
        builds when the user ends the window; the rig emits the same one, so the
        crossed invocation is built by production code, not by the test.

        Raises:
            LookupError: the replica holds no such frame.
            ValueError: the frame offers no close button, so nothing can be pressed.
        """
        frame = self._server._scenes.frame(frame_id)
        if frame is None:
            raise LookupError(frame_id)
        frame.end_button.painted()  # the window was drawn before it was pressed
        self._server._outbox.emit(frame.end_request())

    def resolve_replica(self, element_id: str) -> AbcElement:
        """Return the replica element with ``element_id`` or raise.

        The element returned is the wrapped Display copy, so firing it
        drives the same ``RemoteDispatchGroup`` a real click drives.
        """
        scene = self._server._scenes.resolve_scene(self._scene_id)
        if scene is None:
            msg = (
                f"scene {self._scene_id!r} absent from display replica "
                f"(cannot resolve element {element_id!r})"
            )
            raise LookupError(msg)
        for root in scene.elements:
            found = self._find(root, element_id)
            if found is not None:
                return found
        msg = f"element {element_id!r} not in display replica scene {self._scene_id!r}"
        raise LookupError(msg)

    def cross(self) -> tuple[RemoteEventHandlerInvocation, ...]:
        """Ship every queued Display interaction to the Hub and dispatch it.

        Drains the Display's outbox queue, sends each invocation
        over the ``InMemoryConnection``, reads it back on the Hub end
        through the shared ``Connection`` interface, and hands it to the
        production ``HubInteractionDispatch.dispatch``. Returns the invocations as
        the Hub received them (loop invariant I1 asserts against these).
        """
        pending = tuple(self._server._outbox._queue)
        self._server._outbox._queue.clear()
        for invocation in pending:
            self._display_conn.send_line(message_to_dict(invocation))
        return tuple(self._dispatch_next() for _ in pending)

    def send_raw(self, invocation: RemoteEventHandlerInvocation) -> None:
        """Ship a hand-built (possibly malformed) invocation across the wire.

        Used only by the fail-closed security scenario: a real click can
        never produce a malformed invocation, so this is the sole path that
        feeds the Hub dispatch a hostile input to prove it denies by default.
        """
        self._display_conn.send_line(message_to_dict(invocation))
        self._dispatch_next()

    def inspect(self, scene_id: str) -> dict[str, object]:
        """Return the Display replica's enriched ``inspect_scene`` response."""
        answer = self._server.query_router.handle_query(
            "inspect_scene", {"scene_id": scene_id}
        )
        return answer.result

    def close(self) -> None:
        """Close both ends of the duplex and remove the temp dir; idempotent."""
        self._cleanup.close()
        self._display_conn.close()
        self._hub_conn.close()
        self._tmpdir.cleanup()

    def _dispatch_next(self) -> RemoteEventHandlerInvocation:
        """Read one frame on the Hub end and run production dispatch on it."""
        received = message_from_dict(next(self._hub_reader))
        assert isinstance(received, RemoteEventHandlerInvocation)
        HubInteractionDispatch.dispatch(received)
        return received

    def _find(self, element: object, element_id: str) -> AbcElement | None:
        """Search the replica subtree for ``element_id`` (None = not here).

        A genuine search primitive: absence within one subtree is a normal
        outcome the caller folds into a tree-wide raise, so ``None`` is the
        documented contract rather than a swallowed failure (PY-EH-8).
        """
        if not isinstance(element, AbcElement):
            return None
        if element.id == element_id:
            return element
        for child in element.child_elements():
            found = self._find(child, element_id)
            if found is not None:
                return found
        return None


class _HubRepushClient:
    """Client double the Hub re-push resolves to — routes to the replica.

    Satisfies the one call ``HubInteractionDispatch.dispatch`` makes,
    ``send_scene``, by re-installing the mutated scene into the rig's
    Display replica. Keeps the harness hermetic (no ``DisplayLink``
    socket connect) while still exercising the handler-driven re-push leg.
    """

    _rig: InProcessLoop

    def __new__(cls, rig: InProcessLoop) -> Self:
        self = super().__new__(cls)
        self._rig = rig
        return self

    def send_scene(self, message: SceneMessage) -> None:
        """Re-install the message into the replica, frame fields intact."""
        self._rig.push_framed(message)


class SyncReplicator:
    """Replicator double: ``mark_dirty`` re-pushes the scene synchronously.

    Stands in for the background worker so the click → handler → re-push leg runs
    in-process and deterministically, without a thread or a socket — it snapshots
    the mutated scene from the Hub store and re-installs it into the replica, the
    exact effect the production replicator has once it drains the dirty scene,
    including reclaiming the frame of a scene it found empty.
    """

    _rig: InProcessLoop
    __slots__ = ("_rig",)

    def __new__(cls, rig: InProcessLoop) -> Self:
        self = super().__new__(cls)
        self._rig = rig
        return self

    def mark_dirty(self, scene_id: SceneId) -> None:
        """Snapshot the scene from the Hub store and re-push it to the replica."""
        from punt_lux.hub.frame_owner_facts import NoFrameOwnerFacts

        snapshot = hub_display.reader.snapshot(scene_id)
        snapshot.push(self._rig.repush_client, NoFrameOwnerFacts())
        if snapshot.is_empty:
            # The production sender reclaims a blanked scene's frame after a clean
            # cycle, so a later show may declare the frame afresh.
            hub_display.reader.reclaim_if_rootless(scene_id)

    def mark_menus(self) -> None:
        """Do nothing: the windowless rig has no menu bar to re-read."""
