"""Run a private relay benchmark Hub with one user-placed CLI window."""

from punt_lux.hub.hub_store_factory import hub_display, hub_lifecycle
from punt_lux.hub.luxd import main
from punt_lux.hub.peripherals import display_clients
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.machine_name import MachineName, RememberedName
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope


def seat_probe() -> None:
    """Perform the Display's placement before timing successful scene writes."""
    # Connecting invalidates placements from earlier Display sessions.
    dial = display_clients.asks().connection_id
    caller = ClientIdentity(kind="cli", name="relay-probe", host="127.0.0.1")
    owner = caller.connection_id
    hub_lifecycle.identify(owner, caller, UNOBSERVED)
    frame = ConnectionScopedId.compose(owner, "probe")
    generation = hub_display.show_scene(
        Scope.in_process(owner),
        SceneId(frame),
        [TextElement(id="probe", content="Relay probe")],
        ScenePresentation(frame),
    )
    decision = RoomPlacement(
        layout_id="1" * 32,
        generation=generation,
        serial=1,
        room="a" * 32,
        minimized=False,
        user_placed=True,
    )
    assert hub_display.rooms.receive(frame, frame, decision, received_on=dial)
    assert hub_display.rooms.room_for(Scope.in_process(owner)) == decision.room


if __name__ == "__main__":
    MachineName.recall(RememberedName(HubPaths().dir / "machine-name"))
    seat_probe()
    main()
