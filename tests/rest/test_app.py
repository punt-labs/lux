"""The REST surface assembly, the route-parity guard, and luxd boot.

The parity guard is the completeness net: every public facade operation is either
reachable over REST or in a small, documented MCP-only set. A new operation added
to the facade with no route and no exemption fails this test, so REST cannot
silently fall behind the engine.
"""

from __future__ import annotations

import inspect

from fastapi.routing import APIRoute

from punt_lux.operations.board import BoardOperations
from punt_lux.operations.facade import Operations
from punt_lux.rest import HubHealth, RestSurface

from ._fakes import ForbiddenPort, make_facade

# Operations that live in the facade but are not routed over REST, each with the
# design's reason. publish/subscribe/unsubscribe/receive are session-scoped and
# blocked on the REST session decision — a connection-less REST publish in one
# fixed scope can never deliver, so it is not exposed; drop_session is session
# lifecycle. identify is the MCP session's first-call; REST per-request identity
# resolution is a later step, so identify carries no REST route yet. identity_of
# reads back an MCP session's already-declared identity for the commands layer's
# Ctx — REST resolves its own per-request identity straight from headers instead
# (it never persists a session), so it has no use for this lookup and no route.
# render_table IS routed: a composed table must be CONSTRUCTED
# server-side (its handlers + model are not wire-expressible), so a REST caller
# pushing composed JSON through the generic render gets dead chrome.
_MCP_ONLY = {
    "publish",
    "subscribe",
    "unsubscribe",
    "receive",
    "drop_session",
    "identify",
    "identity_of",
    # Only the bound MCP connection owns its inbox and subscriptions. A REST
    # request cannot select that connection by supplying an identity header.
    "own_session",
    # pending_callbacks is a session-scoped observe of one connection's held
    # invocations; delivery goes through the listen leg's ``take`` drain, so
    # a REST route (which cannot bind to a listener) has no way to be useful.
    "pending_callbacks",
    # relay is the one call every service's own routes make from inside the Hub;
    # there is deliberately no generic route to call any service (DES-107).
    "relay",
}


def _facade_operations() -> set[str]:
    members = inspect.getmembers(Operations, predicate=inspect.isfunction)
    operations = {name for name, _ in members if not name.startswith("_")}
    # Board operations are exposed through the facade's typed board property.
    assert isinstance(make_facade(display_port=ForbiddenPort()).board, BoardOperations)
    operations.update(
        f"board_{name}"
        for name, _ in inspect.getmembers(BoardOperations, predicate=inspect.isfunction)
        if not name.startswith("_")
    )
    return operations


def _routed_operations() -> set[str]:
    surface = RestSurface(make_facade(display_port=ForbiddenPort()))
    return {
        route.name
        for router in surface.routers
        for route in router.routes
        if isinstance(route, APIRoute)
    }


def test_every_facade_operation_is_routed_or_exempt() -> None:
    routed = _routed_operations()
    unrouted = _facade_operations() - routed - _MCP_ONLY
    assert unrouted == set(), f"facade operations with no REST route: {unrouted}"


def test_no_route_names_an_operation_the_facade_lacks() -> None:
    assert _routed_operations() <= _facade_operations()


def test_routed_and_exempt_sets_are_disjoint() -> None:
    # An operation cannot be both routed and MCP-only-exempt: if it were, losing
    # its route would leave every guard green (the exemption would mask the gap).
    assert _routed_operations().isdisjoint(_MCP_ONLY)


def test_exempt_set_names_only_real_operations() -> None:
    # A stale exemption (an op that no longer exists) would silently mask a
    # missing route; keep the set honest.
    assert _facade_operations() >= _MCP_ONLY


def test_surface_exposes_one_router_per_concern() -> None:
    surface = RestSurface(make_facade(display_port=ForbiddenPort()))
    assert len(surface.routers) == 13


def test_no_publish_route_is_mounted() -> None:
    # Pub-sub is session-scoped and blocked on the REST session decision; a 200
    # that can never deliver is worse than no route, so publish is not routed.
    assert "publish" not in _routed_operations()


def test_hub_health_serializes_status_and_sessions() -> None:
    health = HubHealth(sessions=3)
    assert health.model_dump() == {"status": "ok", "sessions": 3}
