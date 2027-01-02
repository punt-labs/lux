"""A blank scene id clears nothing on the Hub either."""

from __future__ import annotations

import pytest

from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations import OpError, RenderRequest

from ._fakes import ForbiddenPort, make_facade


@pytest.mark.parametrize("blank", ["", "  "])
def test_clearing_a_blank_id_is_refused_and_keeps_every_scene(blank: str) -> None:
    facade = make_facade(display_port=ForbiddenPort())
    owner = Scope.client_side(ConnectionId("mcp:owner"))
    for scene_id in ("one", "two"):
        element: dict[str, object] = {"kind": "text", "id": "t", "content": "a"}
        facade.render(RenderRequest(scene_id=scene_id, elements=[element]), scope=owner)

    refused = facade.clear_scene(scope=owner, scene_id=blank)

    listed = facade.list_scenes()
    assert isinstance(refused, OpError), refused
    assert not isinstance(listed, OpError)
    assert len(listed.scenes) == 2
