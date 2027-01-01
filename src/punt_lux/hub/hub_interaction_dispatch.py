"""Hub-side dispatch of display interactions — the D21 return leg.

The display wraps every handler in ``remote_dispatch`` and sends a
:class:`RemoteEventHandlerInvocation` to the Hub. :class:`HubInteractionDispatch`
is where that message lands: it routes a menu launch to the owning session's
callback hold, and everything else to the scene-element fire on the Hub's
authoritative copy. Kept out of the connection registry so "own the display
connection" and "dispatch a display interaction" are each one responsibility.

A ``frame_end`` -- the user pressed a frame's close button -- ends that frame's
content when the frame's declared end action allows it. Placement updates
change Room membership without ending a frame.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from pydantic import ValidationError

from punt_lux.hub.owner_end_relay import OwnerEndRelay
from punt_lux.hub.owner_legs import OwnerLegs
from punt_lux.kernel.tracing import trace
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.room_placement import RoomPlacement

if TYPE_CHECKING:
    from punt_lux.wire.model import RemoteEventHandlerInvocation
    from punt_lux.wire.model.interaction_errors import InteractionError
    from punt_lux.wire.model.session_callback import MenuLeaf

logger = logging.getLogger(__name__)

__all__ = ["HubInteractionDispatch"]

# A fired event's attribution when its element is unowned (a departure
# released it) -- shaped like "__display__", never a real ConnectionId.
_UNOWNED = "__unowned__"


class HubInteractionDispatch:
    """Route a display-originated interaction to its Hub-side handler."""

    __slots__ = ()

    @staticmethod
    @trace
    def dispatch(msg: RemoteEventHandlerInvocation) -> None:
        """Route one display interaction by its action to the right Hub handler.

        A ``menu`` launches the owning session's callback, a ``frame_end``
        ends the frame's content, and everything else fires the scene element
        on its authoritative copy.
        """
        if msg.action == "room_placement":
            HubInteractionDispatch._place(msg)
            return
        if msg.action == "menu":
            HubInteractionDispatch._dispatch_menu_click(msg)
            return
        if msg.action == "frame_end":
            HubInteractionDispatch._end_frame(msg)
            return
        HubInteractionDispatch._fire_scene_element(msg)

    @staticmethod
    def _place(msg: RemoteEventHandlerInvocation) -> None:
        from punt_lux.hub import hub_display

        try:
            placement = RoomPlacement.model_validate(msg.value)
        except ValidationError:
            hub_display.rooms.malformed(msg.received_on)
            logger.warning(
                "Invalid Display placement; reconnect to restore Room access"
            )
            return
        if msg.scene_id:
            hub_display.rooms.receive(
                msg.element_id, msg.scene_id, placement, received_on=msg.received_on
            )
        else:
            hub_display.rooms.malformed(msg.received_on)

    @staticmethod
    def _end_frame(msg: RemoteEventHandlerInvocation) -> None:
        """End the frame a close-button press names, or resync the Display.

        The Hub, not the Display, decides: a Display painting a stale close button
        for a frame since re-declared ``none``, or for one the Hub dropped, is
        refused here. A refusal is logged and the affected scenes are marked dirty,
        so the Display redraws from the Hub's truth; a scene the Hub no longer holds
        resends empty, which blanks the Display's leftover window.
        """
        from punt_lux.hub import hub_clients, hub_display
        from punt_lux.hub.replicator_instance import hub_replicator

        frame_id = msg.element_id
        if msg.scene_id is None:
            logger.warning("frame_end dropped: frame=%s names no scene", frame_id)
            return
        try:
            generation = FrameGeneration.from_wire(msg.value)
        except ValidationError:
            # A close that names no showing is judged as never drawn: it is
            # refused, the scene is resent and the window redraws.
            logger.warning(
                "frame_end carries no generation: frame=%s value=%r",
                frame_id,
                msg.value,
            )
            generation = FrameGeneration.never_shown()
        frames = hub_display.frames
        frames.end_frame(frame_id, SceneId(msg.scene_id), generation).carry_out(
            hub_replicator,
            OwnerEndRelay(OwnerLegs(hub_clients), frames, hub_replicator),
        )

    @staticmethod
    def _fire_scene_element(msg: RemoteEventHandlerInvocation) -> None:
        """Resolve the invocation's element and fire its typed event Hub-side.

        Resolution and its several drop reasons live in
        ``ElementInvocationResolver``; this method is the fire-or-drop decision
        for whatever it hands back. The element builds its own typed event from
        the wire payload (polymorphic dispatch on its ``RemoteDispatchSpec``s); a
        kind the element does not fire is logged and dropped, never fired. The
        handler runs on the Hub's authoritative copy, and the scene is marked
        dirty so the replicator re-sends any mutation it made.
        """
        from punt_lux.hub import hub_display
        from punt_lux.hub.element_invocation_resolver import (
            ElementInvocationResolver,
        )
        from punt_lux.hub.launched_controls import ControlSource
        from punt_lux.hub.replicator_instance import hub_replicator
        from punt_lux.wire.model.ids import ClientId
        from punt_lux.wire.model.interaction_errors import InteractionError

        # A concurrent show or patch must not retire a validated target before fire.
        with hub_display.write_lock():
            if msg.action == "path_clicked" and not hub_display.rooms.accepts(
                msg.received_on
            ):
                return
            resolved = ElementInvocationResolver(hub_display).resolve(msg)
            if resolved is None:
                return
            raw_owner = str(resolved.owner) if resolved.owner is not None else _UNOWNED
            owner_id = ClientId(raw_owner)
            try:
                event = resolved.element.build_remote_event(
                    event_kind=msg.event_kind,
                    scene_id=resolved.scene_id,
                    owner_id=owner_id,
                    value=msg.value,
                )
            except InteractionError as exc:
                HubInteractionDispatch._refuse(msg, resolved.scene_id, exc)
                return
            with ControlSource(resolved, msg.received_on).firing():
                resolved.fire(event, hub_display.write_seam.transaction())
        # A handler may have mutated the scene; the replicator (the sole display
        # writer) resends it. mark_dirty is queue-only, so a click never blocks.
        hub_replicator.mark_dirty(resolved.scene_id)

    @staticmethod
    def _refuse(
        msg: RemoteEventHandlerInvocation, scene_id: SceneId, exc: InteractionError
    ) -> None:
        """Log an interaction the element refused; resync after a stale close.

        A close of a showing the Hub has replaced is no fault of the Display: it
        painted what it was last sent and will get no answer, so the scene is
        resent. Any other refusal is a denied, malformed interaction.
        """
        from punt_lux.hub.replicator_instance import hub_replicator
        from punt_lux.wire.model.stale_showing import StaleShowingError

        if isinstance(exc, StaleShowingError):
            logger.info("hub dispatch element_id=%s: %s", msg.element_id, exc)
            hub_replicator.mark_dirty(scene_id)
            return
        logger.warning("hub dispatch denied element_id=%s: %s", msg.element_id, exc)

    @staticmethod
    def _dispatch_menu_click(msg: RemoteEventHandlerInvocation) -> None:
        """Answer one clicked menu leaf, routing by the leaf's own KIND.

        The leaf id names its kind (:class:`MenuLeaf`): a ``callback`` leaf routes
        to the owning session's callback hold (the Hub's own Details is answered
        here); a ``menu`` leaf is an agent ``menu_set`` item, delivered to that
        session's inbox as a reserved ``lux.menu`` event a listening agent drains
        with ``recv()``. Routing on the parsed kind — not on whether a callback
        happens to exist — keeps a menu item and a same-named callback from being
        confused. A malformed id is logged and dropped; a leaf that lands nowhere
        (a departed session, an owner with no inbox, an unknown callback) re-pushes
        the menu.
        """
        from punt_lux.hub.replicator_instance import hub_replicator
        from punt_lux.wire.model.session_callback import MenuLeaf

        try:
            leaf = MenuLeaf.parse(msg.element_id)
        except ValueError:
            logger.info("malformed menu leaf id=%r; ignoring", msg.element_id)
            return
        landed = (
            HubInteractionDispatch._answer_callback(leaf, msg)
            if leaf.kind == "callback"
            else HubInteractionDispatch._deliver_menu_item(leaf, msg.value)
        )
        if not landed:
            logger.info("menu click %r not delivered; re-pushing menu", msg.element_id)
            hub_replicator.mark_menus()

    @staticmethod
    def _answer_callback(leaf: MenuLeaf, msg: RemoteEventHandlerInvocation) -> bool:
        """Answer a ``callback``-kind leaf; say whether it landed.

        The Hub's own Details command is answered here; every other callback routes
        to its owning live session's hold. A departed session or an unregistered
        callback is not ``routed`` and the caller re-pushes.
        """
        from punt_lux.hub import hub_display
        from punt_lux.hub.details_instance import hub_client_details
        from punt_lux.hub.replicator_instance import hub_callback_router
        from punt_lux.wire.model.session_callback import CallbackInvocation

        invocation = CallbackInvocation(leaf.connection_id, leaf.local_id)
        if invocation.is_details:
            hub_client_details.run(invocation.connection_id)
            return True
        match msg.value:
            case {"room": str() as room}:
                key = hub_display.launches.issue(
                    leaf.connection_id, room, leaf.local_id, received_on=msg.received_on
                )
                if not key:
                    return False
                invocation = CallbackInvocation(leaf.connection_id, leaf.local_id, key)
            case {"room": _}:
                return False
            case _:
                pass  # An ordinary callback still requires its registered visit.
        return hub_callback_router.route(invocation) == "routed"

    @staticmethod
    def _deliver_menu_item(leaf: MenuLeaf, value: object) -> bool:
        """Deliver a ``menu``-kind leaf to its owner's inbox; say whether it landed.

        The owner and the raw item id come straight off the parsed leaf — no
        callback lookup — so a menu item is never mistaken for a same-named
        callback. A departed owner, or one with no inbox, is not ``delivered``.
        """
        from punt_lux.hub.menu_event import MenuSelection
        from punt_lux.hub.replicator_instance import hub_menu_event_router

        selection = MenuSelection.of(leaf.local_id, value)
        return (
            hub_menu_event_router.deliver(leaf.connection_id, selection) == "delivered"
        )
