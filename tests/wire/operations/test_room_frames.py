"""The local listing exposes no hidden scene index or unknown project."""

from __future__ import annotations

from punt_lux.wire.model.frame_provenance import FrameProvenance
from punt_lux.wire.operations.room_frames import RoomFrame, RoomFrames


def test_local_frame_list_projects_only_the_summary() -> None:
    origin = FrameProvenance(host="host", client="Daily", passive=True)
    frame = RoomFrame(
        frame_id="f",
        title="Results",
        minimized=False,
        provenance=origin,
        scene_ids=("scene",),
    )
    listing = RoomFrames(frames=[frame])
    wire = listing.model_dump(mode="json")
    assert wire == {
        "coverage": "local",
        "frames": [
            {
                "frame_id": "f",
                "title": "Results",
                "minimized": False,
                "provenance": {"host": "host", "client": "Daily", "passive": True},
            }
        ],
    }
    assert RoomFrames.model_validate(wire).frames[0].provenance == origin
    assert listing.display_states().frames[0].visibility == "on_screen"
