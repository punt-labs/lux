"""Only the frame flags a sender set travel."""

from __future__ import annotations

import pytest

from punt_lux.wire.operations.render import FrameFlags, FrameSpec, RenderRequest


def _sent(flags: dict[str, bool]) -> RenderRequest:
    """Return the request a Hub reads after a client sends ``flags``."""
    frame = FrameSpec(flags=FrameFlags.model_validate(flags))
    request = RenderRequest(scene_id="s", elements=[], frame=frame)
    return RenderRequest.model_validate_json(request.model_dump_json())


@pytest.mark.parametrize(
    "flags",
    [{"no_collapse": True}, {"floating": True}, {"floating": False}, {}],
)
def test_only_the_flags_the_sender_set_reach_the_display(
    flags: dict[str, bool],
) -> None:
    assert _sent(flags).presentation().frame_flags == flags
