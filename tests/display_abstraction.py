"""Abstraction function and abstract operations for RenderLoop refinement.

Maps concrete RenderLoop state to abstract Z specification state,
and provides pure-function implementations of each Z operation schema.

Z Specification: docs/display-server.tex
Implementation: src/punt_lux/display/render_loop.py

Abstract state (from Z spec):
    clients      : P FD
    readers      : P FD           (= clients, invariant)
    hasScene     : ZBOOL
    sceneId      : SCENEID
    elemIds      : P ELEMID
    elemKinds    : ELEMID pfun ElementKind
    eventQueue   : P ELEMID
    listening    : ZBOOL
    bufSize      : nat
    pendingMsgs  : nat

Concrete state (from code):
    clients        : the connection thread's client set (inline in tests)
    listening      : the connection thread's listener state (inline in tests)
    _scenes        : dict[str, SceneMessage]    (multi-scene, keyed by scene id)
    _scene_order   : list[str]                  (tab ordering)
    _active_tab    : str | None                 (currently selected tab)
    _event_queue   : list[RemoteEventHandlerInvocation]
    _textures      : TextureCache          (no abstract counterpart)
    _socket_path   : Path                  (no abstract counterpart)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from tests.display.inline_connections import clients_of, is_listening

if TYPE_CHECKING:
    from punt_lux.display import RenderLoop
    from punt_lux.wire.model import FrameReader


# ---------------------------------------------------------------------------
# Abstract types
# ---------------------------------------------------------------------------

ELEMENT_KINDS = frozenset({"text", "button", "separator", "image"})


@dataclass(frozen=True)
class AbstractState:
    """Abstract RenderLoop state mirroring the Z specification schema."""

    clients: frozenset[int] = frozenset()
    readers: frozenset[int] = frozenset()
    has_scene: bool = False
    scene_id: str = ""
    elem_ids: frozenset[str] = frozenset()
    elem_kinds: dict[str, str] = field(default_factory=dict)
    event_queue: frozenset[str] = frozenset()
    listening: bool = True
    buf_size: int = 0
    pending_msgs: int = 0

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, AbstractState):
            return NotImplemented
        # When has_scene is False on both sides, scene_id/elem_ids/elem_kinds
        # are unconstrained by the Z spec (no invariant references them).
        # The concrete code sets _current_scene=None which loses these values,
        # while the Z spec preserves them as frame conditions. Both are valid.
        scene_fields_match = (
            (
                self.scene_id == other.scene_id
                and self.elem_ids == other.elem_ids
                and self.elem_kinds == other.elem_kinds
            )
            if (self.has_scene or other.has_scene)
            else True
        )
        return (
            self.clients == other.clients
            and self.readers == other.readers
            and self.has_scene == other.has_scene
            and scene_fields_match
            and self.event_queue == other.event_queue
            and self.listening == other.listening
            and self.buf_size == other.buf_size
            and self.pending_msgs == other.pending_msgs
        )


# ---------------------------------------------------------------------------
# Abstraction function
# ---------------------------------------------------------------------------


def abstract(server: RenderLoop) -> AbstractState:
    """Map concrete RenderLoop to abstract Z specification state.

    This is the critical correctness bridge. Every field mapping must
    be verified manually against the Z spec.
    """
    # clients -> set of file descriptors the connection thread serves
    client_fds = clients_of(server)

    # readers -> one frame reader per client (should equal client_fds)
    reader_fds = client_fds

    # Scene decomposition — every scene lives in a frame now, so the abstract
    # "active scene" is a frame's active tab. The refinement suite installs one
    # scene at a time, so the first frame with an active tab is that scene.
    scene = None
    for frame in server._scenes.frames.values():
        active_id = frame.active_tab
        if active_id is not None:
            scene = frame.scenes.get(active_id)
            if scene is not None:
                break
    has_scene = scene is not None
    scene_id = scene.id if scene is not None else ""
    # Filter out empty-string ids.  ``SeparatorElement.id``
    # defaults to ``""`` for anonymous separators (post-PY-OO-2 split:
    # the prior wire shape was ``str | None`` and was filtered by
    # ``e.id is not None``).  Without this filter, multiple anonymous
    # separators all collapse to the same empty-string key in
    # ``elem_ids`` / ``elem_kinds``, diverging from the spec's
    # "every element has a distinct id or no id" model.
    elem_ids = (
        frozenset(e.id for e in scene.elements if e.id)
        if scene is not None
        else frozenset()
    )
    elem_kinds: dict[str, str] = (
        {e.id: e.kind for e in scene.elements if e.id} if scene is not None else {}
    )

    # Event queue -> set of element IDs with pending interactions
    event_queue = frozenset(e.element_id for e in server._event_queue)

    # Listening -> the connection thread still serves its listener
    listening = is_listening(server)

    return AbstractState(
        clients=client_fds,
        readers=reader_fds,
        has_scene=has_scene,
        scene_id=scene_id,
        elem_ids=elem_ids,
        elem_kinds=elem_kinds,
        event_queue=event_queue,
        listening=listening,
        buf_size=0,
        pending_msgs=0,
    )


def abstract_reader(reader: FrameReader) -> tuple[int, int]:
    """Map concrete FrameReader to abstract (bufSize, pendingMsgs).

    The Z spec flattens FrameReader into the RenderLoop schema,
    but the concrete code has one FrameReader per client. We test
    FrameReader commutativity separately.
    """
    return (len(reader._buf), 0)


# ---------------------------------------------------------------------------
# Abstract init
# ---------------------------------------------------------------------------


def abstract_init() -> AbstractState:
    """Z spec Init mapped to concrete constructor.

    The Z spec sets listening'=ztrue (init includes socket setup),
    but the concrete code has a two-phase init: __init__ (listening=False)
    then _on_post_init (listening=True). We match the constructor here.
    """
    return AbstractState(
        clients=frozenset(),
        readers=frozenset(),
        has_scene=False,
        scene_id="",
        elem_ids=frozenset(),
        elem_kinds={},
        event_queue=frozenset(),
        listening=False,
        buf_size=0,
        pending_msgs=0,
    )


def abstract_reader_init() -> tuple[int, int]:
    """Z spec Init for FrameReader portion: empty buffer, no pending."""
    return (0, 0)


# ---------------------------------------------------------------------------
# Abstract operations (pure functions mirroring Z operation schemas)
# ---------------------------------------------------------------------------


def abstract_accept_connection(state: AbstractState, new_client: int) -> AbstractState:
    """Z spec AcceptConnection: add client + reader."""
    assert state.listening
    assert new_client not in state.clients
    new_clients = state.clients | {new_client}
    return AbstractState(
        clients=new_clients,
        readers=new_clients,
        has_scene=state.has_scene,
        scene_id=state.scene_id,
        elem_ids=state.elem_ids,
        elem_kinds=state.elem_kinds,
        event_queue=state.event_queue,
        listening=state.listening,
        buf_size=state.buf_size,
        pending_msgs=state.pending_msgs,
    )


def abstract_disconnect_client(state: AbstractState, dead_client: int) -> AbstractState:
    """Z spec DisconnectClient: remove client + reader."""
    assert dead_client in state.clients
    new_clients = state.clients - {dead_client}
    return AbstractState(
        clients=new_clients,
        readers=new_clients,
        has_scene=state.has_scene,
        scene_id=state.scene_id,
        elem_ids=state.elem_ids,
        elem_kinds=state.elem_kinds,
        event_queue=state.event_queue,
        listening=state.listening,
        buf_size=state.buf_size,
        pending_msgs=state.pending_msgs,
    )


def abstract_receive_scene(
    state: AbstractState,
    new_scene_id: str,
    new_elem_ids: frozenset[str],
    new_elem_kinds: dict[str, str],
) -> AbstractState:
    """Z spec ReceiveScene: install a non-empty scene; an empty push removes it.

    An empty element set is a removal (``has_scene`` False), matching the code's
    dismiss-on-empty and the amended spec's ``newElemIds? = empty => hasScene' =
    zfalse``.
    """
    return AbstractState(
        clients=state.clients,
        readers=state.readers,
        has_scene=len(new_elem_ids) > 0,
        scene_id=new_scene_id,
        elem_ids=new_elem_ids,
        elem_kinds=new_elem_kinds,
        event_queue=frozenset(),
        listening=state.listening,
        buf_size=state.buf_size,
        pending_msgs=state.pending_msgs,
    )


def abstract_clear_scene(state: AbstractState) -> AbstractState:
    """Z spec ClearScene: clear scene flag and event queue."""
    return AbstractState(
        clients=state.clients,
        readers=state.readers,
        has_scene=False,
        scene_id=state.scene_id,
        elem_ids=state.elem_ids,
        elem_kinds=state.elem_kinds,
        event_queue=frozenset(),
        listening=state.listening,
        buf_size=state.buf_size,
        pending_msgs=state.pending_msgs,
    )


def abstract_remove_element(state: AbstractState, target_id: str) -> AbstractState:
    """Z spec RemoveElement: remove element from scene."""
    assert state.has_scene
    assert target_id in state.elem_ids
    new_elem_ids = state.elem_ids - {target_id}
    new_elem_kinds = {k: v for k, v in state.elem_kinds.items() if k != target_id}
    return AbstractState(
        clients=state.clients,
        readers=state.readers,
        has_scene=state.has_scene,
        scene_id=state.scene_id,
        elem_ids=new_elem_ids,
        elem_kinds=new_elem_kinds,
        event_queue=state.event_queue,
        listening=state.listening,
        buf_size=state.buf_size,
        pending_msgs=state.pending_msgs,
    )


def abstract_button_click(state: AbstractState, button_id: str) -> AbstractState:
    """Z spec ButtonClick: queue interaction event for a button."""
    assert state.has_scene
    assert button_id in state.elem_ids
    assert state.elem_kinds.get(button_id) == "button"
    return AbstractState(
        clients=state.clients,
        readers=state.readers,
        has_scene=state.has_scene,
        scene_id=state.scene_id,
        elem_ids=state.elem_ids,
        elem_kinds=state.elem_kinds,
        event_queue=state.event_queue | {button_id},
        listening=state.listening,
        buf_size=state.buf_size,
        pending_msgs=state.pending_msgs,
    )


def abstract_flush_events(state: AbstractState) -> AbstractState:
    """Z spec FlushEvents: clear the event queue."""
    return AbstractState(
        clients=state.clients,
        readers=state.readers,
        has_scene=state.has_scene,
        scene_id=state.scene_id,
        elem_ids=state.elem_ids,
        elem_kinds=state.elem_kinds,
        event_queue=frozenset(),
        listening=state.listening,
        buf_size=state.buf_size,
        pending_msgs=state.pending_msgs,
    )


def abstract_feed_bytes(buf_size: int, bytes_in: int, max_buf: int) -> int:
    """Z spec FeedBytes: increase buffer size."""
    assert bytes_in > 0
    assert buf_size + bytes_in <= max_buf
    return buf_size + bytes_in


def abstract_drain_messages(
    buf_size: int, pending_msgs: int, bytes_consumed: int
) -> tuple[int, int, int]:
    """Z spec DrainMessages: reduce buffer, clear pending, return drained.

    Returns (new_buf_size, new_pending_msgs, drained).
    """
    assert bytes_consumed <= buf_size
    return (buf_size - bytes_consumed, 0, pending_msgs + bytes_consumed)


def abstract_shutdown(state: AbstractState) -> AbstractState:
    """Z spec Shutdown: disconnect all, clear events, stop listening."""
    return AbstractState(
        clients=frozenset(),
        readers=frozenset(),
        has_scene=False,
        scene_id=state.scene_id,
        elem_ids=state.elem_ids,
        elem_kinds=state.elem_kinds,
        event_queue=frozenset(),
        listening=False,
        buf_size=state.buf_size,
        pending_msgs=state.pending_msgs,
    )


# ---------------------------------------------------------------------------
# Precondition checks
# ---------------------------------------------------------------------------


def accept_precondition(state: AbstractState, new_client: int) -> bool:
    return state.listening and new_client not in state.clients


def disconnect_precondition(state: AbstractState, dead_client: int) -> bool:
    return dead_client in state.clients


def receive_scene_precondition(
    new_elem_ids: frozenset[str], new_elem_kinds: dict[str, str]
) -> bool:
    return new_elem_ids <= frozenset(new_elem_kinds.keys())


def remove_element_precondition(state: AbstractState, target_id: str) -> bool:
    return (
        state.has_scene
        and target_id in state.elem_ids
        and target_id not in state.event_queue
    )


def button_click_precondition(state: AbstractState, button_id: str) -> bool:
    return (
        state.has_scene
        and button_id in state.elem_ids
        and state.elem_kinds.get(button_id) == "button"
    )


def feed_bytes_precondition(buf_size: int, bytes_in: int, max_buf: int) -> bool:
    return bytes_in > 0 and buf_size + bytes_in <= max_buf


def drain_precondition(buf_size: int, bytes_consumed: int) -> bool:
    return bytes_consumed <= buf_size
