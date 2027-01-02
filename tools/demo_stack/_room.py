"""A saved local placement for the private demo Hub's CLI window."""

from __future__ import annotations

import os
import runpy
import sys
from pathlib import Path
from uuid import uuid4

from punt_lux.display.settings.rooms_content import RoomsContent
from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.display.tiling.layout_snapshot import (
    AbsentPlace,
    LayoutSnapshot,
    SavedRoom,
)
from punt_lux.display.tiling.place_key import PlaceKey
from punt_lux.display.tiling.split_nodes import Vacant
from punt_lux.hub import hub_display, hub_lifecycle
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope


def _seed(frame: str) -> None:
    path = Path.cwd() / "home" / ".punt-labs" / "lux" / "rooms.json"
    if path.exists():
        return  # A Hub restart must preserve any moves made in the demo.
    key = PlaceKey(HubId.current().hostname, frame)
    room = SavedRoom(uuid4().hex, 1, (key,), Vacant(key).to_wire())
    place = AbsentPlace(key, "tiled", room.id, user_placed=True)
    layout = LayoutSnapshot(1, (room,), (place,))
    RoomsFile(path).write({**RoomsContent(layout).to_dict(), "layout_id": uuid4().hex})


def _start() -> None:
    root = Path.cwd()
    if (
        not root.name.startswith("lux-demo-")
        or Path.home() != root / "home"
        or os.environ.get("LUX_SOCKET") != str(root / "run" / "display.sock")
        or not os.environ.get("DISPLAY")
    ):
        raise SystemExit("a demo window requires the private stack environment")

    identity = ClientIdentity.model_validate_json(sys.argv[1])
    frame = ConnectionScopedId.compose(identity.connection_id, sys.argv[2])
    _seed(frame)
    owner = identity.connection_id
    hub_lifecycle.identify(owner, identity, UNOBSERVED)
    hub_display.show_scene(
        Scope.in_process(owner),
        SceneId(frame),
        [TextElement(id="client", content=identity.name)],
        ScenePresentation(frame, "Demo client", frame_title="Demo client"),
    )
    # The real Display restores this window and reports its placement to the Hub.
    sys.argv = sys.argv[3:]
    runpy.run_path(sys.argv[0], run_name="__main__")


if __name__ == "__main__":
    _start()
