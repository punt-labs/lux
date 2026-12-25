"""Scene ids holding a slash, and empty ones, through the client and the routes."""

from __future__ import annotations

import pytest

from punt_lux.client._rest_transport import _RestTransport
from punt_lux.client.facade import LuxClient
from punt_lux.wire.operations import (
    InspectScope,
    OpError,
    RenderRequest,
    RenderTableRequest,
    UpdateRequest,
)
from tests.client.test_rest_transport import SurfaceTransport

from ._fakes import DEFAULT_IDENTITY_MODEL, make_client

SLASHED = "docs/readme.md"
REFUSED = OpError(code="invalid_request", reason="scene id must not be empty")


def client() -> LuxClient:
    rest = _RestTransport(SurfaceTransport(make_client()), DEFAULT_IDENTITY_MODEL)
    return LuxClient(rest, DEFAULT_IDENTITY_MODEL)


def rendered(scene_id: str) -> RenderRequest:
    return RenderRequest(
        scene_id=scene_id, elements=[{"kind": "text", "id": "t", "content": "a"}]
    )


def ids(lux: LuxClient) -> list[str]:
    listed = lux.sync.list_scenes()
    assert not isinstance(listed, OpError), listed
    return sorted(scene.local_id for scene in listed.scenes)


def test_a_scene_id_with_a_slash_works_on_every_route() -> None:
    lux = client()
    ops, scope = lux.sync, lux.scope
    table = RenderTableRequest(scene_id=SLASHED, columns=["a"], rows=[["1"]])
    patch = UpdateRequest.parse([{"id": "t", "set": {"content": "b"}}])

    shown = ops.render(rendered(SLASHED), scope=scope)
    assert not isinstance(shown, OpError), shown
    updated = ops.update(SLASHED, patch, scope=scope)
    assert not isinstance(updated, OpError), updated
    found = ops.inspect_scene(SLASHED, scope=scope, facts=InspectScope())
    assert not isinstance(found, OpError), found
    tabled = ops.render_table(table, scope=scope)
    assert not isinstance(tabled, OpError), tabled
    assert ids(lux) == [SLASHED]
    cleared = ops.clear_scene(scene_id=SLASHED, scope=scope)
    assert not isinstance(cleared, OpError), cleared
    assert ids(lux) == []


@pytest.mark.parametrize("blank", ["", "  "])
def test_an_empty_scene_id_is_refused_and_clears_nothing(blank: str) -> None:
    lux = client()
    ops, scope = lux.sync, lux.scope
    for scene_id in ("one", "two"):
        ops.render(rendered(scene_id), scope=scope)

    assert ops.clear_scene(scene_id=blank, scope=scope) == REFUSED
    assert ops.inspect_scene(blank, scope=scope, facts=InspectScope()) == REFUSED
    patch = UpdateRequest.parse([{"id": "t", "set": {"content": "b"}}])
    assert ops.update(blank, patch, scope=scope) == REFUSED
    assert ids(lux) == ["one", "two"]
