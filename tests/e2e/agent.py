"""SimulatedAgent — the driver that exercises the real client/tool surface.

The agent performs the same Hub-side operations the production MCP tools
perform (``show`` -> ``hub_element_factory`` + ``ElementTreeValidator`` +
``hub_display.show_scene`` + the Display push; ``subscribe`` ->
``Operations.subscribe``; ``recv`` -> ``bind_inbox``;
``update`` -> ``hub_display.apply`` + re-push), plus the addressable
inject. It drives the full bidirectional circle for one scenario and
returns a ``LoopObservation`` the invariants assert against.

The return path is a **closed causal chain**: the agent reacts by mutating
the UI and re-pushing ONLY when the subscribed business event was actually
delivered. If nothing arrives, the agent does not react — so I5 proves the
agent reacted *because* the event arrived, not merely that an update landed.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Self, cast

from punt_lux.hub import hub, hub_display, hub_lifecycle
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.inbox import bind_inbox, drain_inbox
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.tools.tools import OPERATIONS
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.container_interaction import (
    HeaderToggled,
    ModalClosed,
    TabChanged,
)
from punt_lux.wire.model.dialog_interaction import DialogClosed
from punt_lux.wire.model.element_abc import Element as AbcElement
from punt_lux.wire.model.elements.button import ButtonElement
from punt_lux.wire.model.elements.checkbox import CheckboxElement
from punt_lux.wire.model.elements.collapsing_header import CollapsingHeaderElement
from punt_lux.wire.model.elements.color_picker import ColorPickerElement
from punt_lux.wire.model.elements.combo import ComboElement
from punt_lux.wire.model.elements.dialog import DialogElement
from punt_lux.wire.model.elements.draw import DrawElement
from punt_lux.wire.model.elements.input_number import InputNumberElement
from punt_lux.wire.model.elements.input_text import InputTextElement
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.elements.modal import ModalElement
from punt_lux.wire.model.elements.radio import RadioElement
from punt_lux.wire.model.elements.selectable import SelectableElement
from punt_lux.wire.model.elements.slider import SliderElement
from punt_lux.wire.model.elements.tab_bar import TabBarElement
from punt_lux.wire.model.elements.table import TableElement
from punt_lux.wire.model.elements.tree import TreeElement
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId, Topic
from punt_lux.wire.model.interaction import ButtonClicked, ValueChanged
from punt_lux.wire.model.link_interaction import LinkClicked
from punt_lux.wire.model.node_selection_interaction import NodeSelected
from punt_lux.wire.model.node_toggle_interaction import NodeToggled
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.selection_interaction import RowSelectionChanged
from punt_lux.wire.model.update import AddElement, SetProperty
from punt_lux.wire.model.validation_walk import ElementTreeValidator
from punt_lux.wire.operations.pubsub_acks import Subscribed

from .rig import SyncReplicator
from .scenario import (
    COLOR_COMMIT_VALUE,
    COMBO_COMMIT_INDEX,
    DRAW_CLICK_REGION,
    INPUT_COMMIT_TEXT,
    MARKDOWN_LINK_HREF,
    NUMBER_COMMIT_VALUE,
    RADIO_COMMIT_INDEX,
    SLIDER_COMMIT_VALUE,
)
from .target_handlers import RecordingClickHandler

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from punt_lux.wire.model.element import Element as DomainElement
    from punt_lux.wire.model.event_protocol import Event
    from punt_lux.wire.model.messages.observer import ObserverMessage
    from punt_lux.wire.model.messages.remote_invocation import (
        RemoteEventHandlerInvocation,
    )

    from .rig import InProcessLoop
    from .scenario import Scenario

__all__ = ["LoopObservation", "SimulatedAgent"]


@dataclass(frozen=True, slots=True)
class LoopObservation:
    """Everything one full loop run observed, for the invariants to assert.

    Captures both directions and three inspection snapshots: the replica
    after ``show`` (before the click), after dispatch (the handler-driven
    re-push already applied), and after the agent's return-path reaction.
    ``reacted`` records whether the agent reacted — gated on delivery — so
    I5 can prove the causal link.
    """

    owner: ConnectionId
    crossed: tuple[RemoteEventHandlerInvocation, ...]
    recorder: RecordingClickHandler
    delivered: tuple[ObserverMessage, ...]
    post_show_inspection: dict[str, object]
    post_dispatch_inspection: dict[str, object]
    post_react_inspection: dict[str, object]
    reacted: bool


class SimulatedAgent:
    """One connection driving show/subscribe/inject/recv/update/inspect.

    Constructed with its own ``ConnectionId`` so two agents can prove
    connection-scoped isolation on the same live loop.
    """

    _connection_id: ConnectionId
    _rig: InProcessLoop

    # Kinds whose injected interaction is a ``ValueChanged`` carrying a fixed
    # commit value (an edit/drag/pick has no structural source, so the agent
    # injects a constant). Checkbox is excluded — its value derives from state.
    _FIXED_VALUE_COMMITS: ClassVar[
        tuple[tuple[type, bool | int | float | str], ...]
    ] = (
        (InputTextElement, INPUT_COMMIT_TEXT),
        (SliderElement, SLIDER_COMMIT_VALUE),
        (InputNumberElement, NUMBER_COMMIT_VALUE),
        (ColorPickerElement, COLOR_COMMIT_VALUE),
        (ComboElement, COMBO_COMMIT_INDEX),
        (RadioElement, RADIO_COMMIT_INDEX),
    )

    def __new__(cls, *, connection_id: str, rig: InProcessLoop) -> Self:
        self = super().__new__(cls)
        self._connection_id = ConnectionId(connection_id)
        self._rig = rig
        return self

    def scoped(self, local: str) -> SceneId:
        """Name the scene as the Hub and Display know it."""
        return SceneId(ConnectionScopedId.compose(self._connection_id, local))

    def _contact(self) -> Scope:
        origin = self._rig.terminal()
        hub_lifecycle.arrive(self._connection_id, UNOBSERVED)
        return Scope.in_process(self._connection_id).from_terminal(origin)

    @property
    def connection_id(self) -> ConnectionId:
        """Return this agent's connection scope."""
        return self._connection_id

    # -- the full circle ---------------------------------------------------

    def run(self, scenario: Scenario) -> LoopObservation:
        """Drive the whole bidirectional loop and return what it observed."""
        return self.run_subscribed_to(scenario, scenario.topic)

    def run_subscribed_to(
        self, scenario: Scenario, subscribe_topic: str
    ) -> LoopObservation:
        """Drive the loop while subscribed to ``subscribe_topic``.

        The normal run subscribes to the scenario's own topic. Passing a
        different topic drives the causal-gate negative case: the handler
        still publishes the scenario topic, but nothing is delivered to this
        connection, so the agent must NOT react.
        """
        recorder = self.show(scenario)
        self.subscribe(subscribe_topic)
        post_show = self.inspect(scenario.scene_id)
        crossed = self.inject(scenario.target_element_id)
        post_dispatch = self.inspect(scenario.scene_id)
        delivered = self.drain()
        reacted = bool(delivered)
        if reacted:
            self.update(scenario.scene_id, scenario.react)
        post_react = self.inspect(scenario.scene_id)
        return LoopObservation(
            owner=self._connection_id,
            crossed=crossed,
            recorder=recorder,
            delivered=delivered,
            post_show_inspection=post_show,
            post_dispatch_inspection=post_dispatch,
            post_react_inspection=post_react,
            reacted=reacted,
        )

    # -- the tool surface (production Hub-side operations) -----------------

    def show(self, scenario: Scenario) -> RecordingClickHandler:
        """Install the scene: decode, wire handlers, validate, push.

        Returns the view-logic recorder wired onto the target element so
        the caller can assert the UI-handler mechanism fired (I6). Installs
        the scenario's ``PublishSource`` — a no-op for wire-declared
        publishes, an agent-wired ``PublishingHandler`` for payload ones.
        """
        sid = self.scoped(scenario.scene_id)
        factory = hub_element_factory(self._connection_id)
        roots = [factory.element_from_dict(e) for e in scenario.wire_elements()]
        target = self._find_target(roots, scenario.target_element_id)
        event_type = self._event_type_for(target)
        recorder = RecordingClickHandler()
        target.add_handler(event_type, recorder)
        scenario.publish.install(
            target, connection_id=str(self._connection_id), event_type=event_type
        )
        report = ElementTreeValidator().validate_tree(roots)
        assert report.ok, report.describe()
        hub_display.show_scene(
            self._contact(),
            sid,
            cast("Sequence[DomainElement]", roots),
            ScenePresentation(frame_id=sid),
        )
        SyncReplicator(self._rig).mark_dirty(sid)
        return recorder

    def subscribe(self, topic: str) -> None:
        """Bind the inbox writer and subscribe the connection to ``topic``."""
        result = OPERATIONS.subscribe(topic, scope=self._contact())
        assert isinstance(result, Subscribed), result
        assert Topic(topic) in hub.topics_for(self._connection_id)

    def inject(self, element_id: str) -> tuple[RemoteEventHandlerInvocation, ...]:
        """Fire the replica element's real handler and cross the interaction.

        Firing the wrapped Display copy drives the same ``RemoteDispatchGroup``
        a GLFW click drives, so the crossed invocation is byte-identical to a
        real click's.
        """
        element = self._rig.resolve_replica(element_id)
        element.fire(self._event_for(element))
        return self._rig.cross()

    def recv(self, timeout: float = 1.0) -> ObserverMessage | None:
        """Return the next business event on this connection's inbox, or None."""
        return asyncio.run(bind_inbox(self._connection_id).take(timeout))

    def drain(self) -> tuple[ObserverMessage, ...]:
        """Snapshot every business event delivered to this connection's inbox."""
        return drain_inbox(self._connection_id)

    def update(self, scene_id: str, react: Sequence[object]) -> None:
        """React: patch Hub authority once per patch, then re-push whole scene.

        The Hub stays authoritative — each field patch lands on the Hub copy
        via ``apply(SetProperty(...))`` — and the replica is replaced whole
        (target.md's whole-UI resend), so ``inspect_scene`` reflects the
        change only via the re-push, never a local Display edit. A realistic
        reaction is several patches (advance a bar AND relabel it), applied
        before one re-push.
        """
        from .scenario import ReactPatch

        scope = self._contact()
        sid = self.scoped(scene_id)
        for patch in react:
            assert isinstance(patch, ReactPatch)
            hub_display.apply(
                scope,
                SetProperty(
                    scene_id=sid,
                    element_id=ElementId(patch.element_id),
                    field=patch.field,
                    value=patch.value,
                ),
            )
        SyncReplicator(self._rig).mark_dirty(sid)

    def inspect(self, scene_id: str) -> dict[str, object]:
        """Return the Display replica's enriched ``inspect_scene`` response."""
        return self._rig.inspect(self.scoped(scene_id))

    def install_extra_root(self, scene_id: str, wire: Mapping[str, object]) -> None:
        """Install one extra scene-root into ``HubDisplay`` via the Hub factory.

        Decodes ``wire`` through the same connection-scoped Hub factory and
        adds it as a root this connection owns. Used by the non-ABC deny-path
        fixture to place a legacy (non-ABC) element in the store so the
        dispatch has a real non-ABC target to resolve and reject.
        """
        factory = hub_element_factory(self._connection_id)
        elem = cast("DomainElement", factory.element_from_dict(dict(wire)))
        hub_display.apply(
            self._contact(),
            AddElement(scene_id=self.scoped(scene_id), element=elem, parent_id=None),
        )

    # -- helpers -----------------------------------------------------------

    def _find_target(
        self, roots: Sequence[object], target_element_id: str
    ) -> AbcElement:
        """Return the authoritative ABC element with ``target_element_id`` or raise."""
        for root in roots:
            found = self._find(root, target_element_id)
            if found is not None:
                return found
        msg = f"target {target_element_id!r} not in composed surface"
        raise LookupError(msg)

    def _find(self, element: object, element_id: str) -> AbcElement | None:
        """Search an ABC subtree for ``element_id`` (None = not in this subtree)."""
        if not isinstance(element, AbcElement):
            return None
        if element.id == element_id:
            return element
        for child in element.child_elements():
            found = self._find(child, element_id)
            if found is not None:
                return found
        return None

    def _event_for(self, element: AbcElement) -> Event:
        """Build the typed event a real interaction on ``element`` fires.

        Placeholder identity fields match the display-tier click
        (``ButtonRenderer`` uses ``"__display__"``); the wrapped
        ``RemoteDispatchGroup`` reads only the event type, deriving the
        wire value and reusing its own captured element_id/action.
        """
        if isinstance(element, ButtonElement):
            return ButtonClicked(
                scene_id=SceneId("__display__"),
                element_id=ElementId(element.id),
                owner_id=ClientId("__display__"),
            )
        if isinstance(element, CheckboxElement):
            return ValueChanged(
                scene_id=SceneId("__display__"),
                element_id=ElementId(element.id),
                owner_id=ClientId("__display__"),
                value=not element.value,
            )
        if isinstance(element, SelectableElement):
            return ValueChanged(
                scene_id=SceneId("__display__"),
                element_id=ElementId(element.id),
                owner_id=ClientId("__display__"),
                value=not element.selected,
            )
        if isinstance(element, DrawElement):
            return ValueChanged(
                scene_id=SceneId("__display__"),
                element_id=ElementId(element.id),
                owner_id=ClientId("__display__"),
                value=element.selection_value(DRAW_CLICK_REGION),
            )
        for elem_type, value in self._FIXED_VALUE_COMMITS:
            if isinstance(element, elem_type):
                return ValueChanged(
                    scene_id=SceneId("__display__"),
                    element_id=ElementId(element.id),
                    owner_id=ClientId("__display__"),
                    value=value,
                )
        return self._container_event_for(element)

    def _container_event_for(self, element: AbcElement) -> Event:
        """Build the typed event a user's gesture on a container ``element`` fires."""
        if isinstance(element, CollapsingHeaderElement):
            return HeaderToggled(
                scene_id=SceneId("__display__"),
                element_id=ElementId(element.id),
                owner_id=ClientId("__display__"),
                open_=not element.open,
            )
        if isinstance(element, TabBarElement):
            return TabChanged(
                scene_id=SceneId("__display__"),
                element_id=ElementId(element.id),
                owner_id=ClientId("__display__"),
                tab_id=self._other_tab(element),
            )
        if isinstance(element, TableElement):
            row_ids, anchor = self._table_selection(element)
            return RowSelectionChanged(
                scene_id=SceneId("__display__"),
                element_id=ElementId(element.id),
                owner_id=ClientId("__display__"),
                row_ids=row_ids,
                anchor=anchor,
            )
        if isinstance(element, TreeElement) and element.selection_mode == "none":
            first = element.nodes[0]
            return NodeToggled(
                scene_id=SceneId("__display__"),
                element_id=ElementId(element.id),
                owner_id=ClientId("__display__"),
                node_id=first.id,
                open_=not first.open,
            )
        if isinstance(element, TreeElement):
            return NodeSelected(
                scene_id=SceneId("__display__"),
                element_id=ElementId(element.id),
                owner_id=ClientId("__display__"),
                node_id=self._last_node_id(element),
            )
        if isinstance(element, MarkdownElement):
            return LinkClicked(
                scene_id=SceneId("__display__"),
                element_id=ElementId(element.id),
                owner_id=ClientId("__display__"),
                href=MARKDOWN_LINK_HREF,
            )
        if isinstance(element, ModalElement):
            return ModalClosed(
                scene_id=SceneId("__display__"),
                element_id=ElementId(element.id),
                owner_id=ClientId("__display__"),
                generation=element.generation,
            )
        if isinstance(element, DialogElement):
            return DialogClosed(
                scene_id=SceneId("__display__"),
                element_id=ElementId(element.id),
                owner_id=ClientId("__display__"),
                generation=element.generation,
            )
        msg = f"no synthetic event for element kind of {element.id!r}"
        raise TypeError(msg)

    @staticmethod
    def _last_node_id(element: TreeElement) -> str:
        """Return the last addressable node's id — the node the user clicks."""
        ids = [node_id for node in element.nodes for node_id in node.ids()]
        if not ids:
            msg = f"tree {element.id!r} has no addressable node to click"
            raise ValueError(msg)
        return ids[-1]

    @staticmethod
    def _other_tab(element: TabBarElement) -> str:
        """Return a tab id different from the active one — the user's switch target."""
        for tab in element.tabs:
            if tab.tab_id != element.active_tab:
                return tab.tab_id
        msg = f"tab_bar {element.id!r} has no tab to switch to"
        raise ValueError(msg)

    @staticmethod
    def _table_selection(element: TableElement) -> tuple[tuple[str, ...], str]:
        """Return the (row_ids, anchor) the user's gesture over the grid selects.

        A multi-select grid gets a shift/box gesture: the first and last rows,
        anchored on the last-touched (last) row. A single-select grid can hold
        one row at a time, so it gets a plain click on a middle row, anchored on
        that row — the gesture an app that acts on one row actually receives.
        Both are deterministic so the scenario's expected payload agrees with the
        crossed invocation.
        """
        ids = [element.row_id(row) for row in element.rows]
        if not ids:
            msg = f"table {element.id!r} has no rows to select"
            raise ValueError(msg)
        if element.selection_mode == "single":
            clicked = ids[len(ids) // 2]
            return (clicked,), clicked
        return (ids[0], ids[-1]), ids[-1]

    def _event_type_for(self, element: AbcElement) -> type[Event]:
        """Return the interaction event type the target fires."""
        if isinstance(element, ButtonElement):
            return ButtonClicked
        if isinstance(
            element,
            CheckboxElement
            | InputTextElement
            | InputNumberElement
            | SliderElement
            | ColorPickerElement
            | ComboElement
            | RadioElement
            | SelectableElement
            | DrawElement,
        ):
            return ValueChanged
        if isinstance(element, CollapsingHeaderElement):
            return HeaderToggled
        if isinstance(element, TabBarElement):
            return TabChanged
        if isinstance(element, TableElement):
            return RowSelectionChanged
        if isinstance(element, TreeElement):
            return NodeToggled if element.selection_mode == "none" else NodeSelected
        if isinstance(element, MarkdownElement):
            return LinkClicked
        if isinstance(element, ModalElement):
            return ModalClosed
        if isinstance(element, DialogElement):
            return DialogClosed
        msg = f"no interaction event type for element kind of {element.id!r}"
        raise TypeError(msg)
