"""HubComposition — luxd's one wiring of its Hub singletons.

Both surfaces are built from this recipe, so what it must guarantee is that
either one asking produces the same shape: a facade over the process store, and
a Details renderer the domain dispatch can run.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING
from unittest.mock import patch

from punt_lux.hub.details_instance import hub_client_details
from punt_lux.hub.hub_composition import HubComposition
from punt_lux.hub.luxd import build_app
from punt_lux.hub.path_clicks import PathOpenerBinding
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations import Operations
from punt_lux.operations.ports import HubPorts
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations import OpError

if TYPE_CHECKING:
    import pytest


def test_the_recipe_composes_the_facade_every_surface_calls() -> None:
    assert isinstance(HubComposition.operations(), Operations)


def test_the_ports_carry_the_hub_collaborators() -> None:
    ports = HubComposition.ports()

    assert isinstance(ports, HubPorts)
    # The element factory is per-connection, so it answers with a decoder.
    assert ports.element_factory(ConnectionId("c1")) is not None


def test_both_surfaces_require_placement_for_inventory() -> None:
    """Neither composition root may disclose an inventory to an outside client."""
    first = HubComposition.operations()
    second = HubComposition.operations()
    outside = Scope.in_process(ConnectionId("unplaced"))
    for facade in (first, second):
        assert isinstance(facade.list_scenes(scope=outside), OpError)
        assert isinstance(facade.list_scenes(), OpError)
        assert isinstance(facade.list_clients(), OpError)
    assert first.room_status(scope=outside) == second.room_status(scope=outside)


def test_composing_the_facade_leaves_the_path_opener_bound_as_it_was() -> None:
    with patch.object(PathOpenerBinding, "bind") as bind:
        HubComposition.operations()

    bind.assert_not_called()


def test_the_served_app_binds_the_path_opener_once() -> None:
    with patch.object(PathOpenerBinding, "bind") as bind:
        build_app()

    bind.assert_called_once()


def test_binding_details_installs_a_renderer_the_dispatch_can_run(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A real renderer refuses an unknown connection; the Null Object would not.

    The two say different things in the log, so the line distinguishes a bound
    renderer from the stand-in that is in place before any root has run.
    """
    HubComposition.bind_client_details()

    with caplog.at_level(logging.INFO):
        hub_client_details.run(ConnectionId("nobody-is-connected-as-this"))

    assert "no longer holds a session for" in caplog.text
    assert "before luxd bound its renderer" not in caplog.text
