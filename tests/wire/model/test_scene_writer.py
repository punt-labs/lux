"""HubSceneWriter removal semantics — idempotent absent, loud cross-connection.

``RemoveElement`` is idempotent: removing an id that is not installed is a no-op,
not a batch rejection, so a client can re-issue a remove without racing the
store. Ownership is still enforced loud — a remove of an installed element owned
by another connection is refused whole.

These tests drive the real ``HubSceneWriter.apply`` path, not a stub: the batch
is parsed, staged, committed, and the store is inspected through ``HubDisplay``
after the write.
"""

from __future__ import annotations

import logging
from typing import final

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_display import UnknownElementError
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.scene_writer import HubSceneWriter, SceneScope
from punt_lux.hub.write_result import WriteAccepted, WriteRejected
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.ids import ElementId, SceneId
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.update import AddElement

_SCENE = SceneId("writer-scene")
_OWNER = ConnectionId("owner-conn")
_OTHER = ConnectionId("other-conn")
_ELEM_ID = ElementId("t1")
_SECOND_ID = ElementId("t2")


@final
class _Clock:
    """A hand-advanced monotonic clock, so lease expiry is deterministic."""

    def __init__(self, now: float = 0.0) -> None:
        self._now = now

    def __call__(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


def _seed_one_text() -> HubStoreFactory:
    """Install a single ABC text root owned by ``_OWNER``."""
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    hub_display = factory.display
    lifecycle = factory.lifecycle
    lifecycle.arrive(_OWNER, UNOBSERVED)
    text = TextElement(id=str(_ELEM_ID), content="hello")
    hub_display.apply(
        Scope.in_process(_OWNER),
        AddElement(scene_id=_SCENE, element=text, parent_id=None),
    )
    return factory


def _seed_two_texts() -> HubStoreFactory:
    """Install two ABC text roots (``t1``, ``t2``) owned by ``_OWNER``."""
    factory = _seed_one_text()
    hub_display = factory.display
    second = TextElement(id=str(_SECOND_ID), content="world")
    hub_display.apply(
        Scope.in_process(_OWNER),
        AddElement(scene_id=_SCENE, element=second, parent_id=None),
    )
    return factory


def test_remove_present_owned_element_evicts_it() -> None:
    """The happy path: an owner removing a present, owned element evicts it.

    Nothing else proved that normal removal still reaches the store after the
    ``is_present`` / ``ElementIndex.contains`` staging refactor — an absent-skip
    that also skipped present removals would pass every idempotency test.
    """
    factory = _seed_one_text()
    hub_display = factory.display
    writer = HubSceneWriter(hub_display)

    result = writer.apply(
        SceneScope(Scope.in_process(_OWNER), _SCENE),
        [{"id": str(_ELEM_ID), "remove": True}],
    )

    assert isinstance(result, WriteAccepted)
    with pytest.raises(UnknownElementError):
        hub_display.resolve(_SCENE, _ELEM_ID)


def test_absent_removal_skip_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The idempotent absent-removal skip leaves a diagnosable trace.

    A mistyped id must not vanish silently: the skip emits a DEBUG line naming
    the absent id and scene so an operator can find the typo in the Hub log.
    """
    factory = _seed_one_text()
    hub_display = factory.display
    writer = HubSceneWriter(hub_display)

    with caplog.at_level(logging.DEBUG, logger="punt_lux.hub.scene_writer"):
        writer.apply(
            SceneScope(Scope.in_process(_OWNER), _SCENE),
            [{"id": "submit-buton", "remove": True}],
        )

    assert any(
        "submit-buton" in r.getMessage() and str(_SCENE) in r.getMessage()
        for r in caplog.records
    )


def test_remove_absent_by_non_owner_is_accepted() -> None:
    """A stranger removing a ghost id gets ``ack`` — ownership is never consulted.

    Staging orders ``is_present`` before the owner check, so an absent target
    short-circuits before ownership matters. This is the intended contract: a
    no-op on a non-existent element leaks nothing and mutates nothing, so the
    idempotent ``ack`` is correct even when the caller owns nothing in the scene.
    """
    factory = _seed_one_text()
    hub_display = factory.display
    lifecycle = factory.lifecycle
    lifecycle.arrive(_OTHER, UNOBSERVED)
    writer = HubSceneWriter(hub_display)

    result = writer.apply(
        SceneScope(Scope.in_process(_OTHER), _SCENE), [{"id": "ghost", "remove": True}]
    )

    assert isinstance(result, WriteAccepted)
    # The stranger's phantom remove left the owned element untouched.
    assert isinstance(hub_display.resolve(_SCENE, _ELEM_ID), TextElement)


def test_mixed_batch_absent_skip_does_not_abort_field_or_present_removal() -> None:
    """One batch: a field patch, an absent removal, and a present removal.

    The absent skip must not abort the committed field realization or the present
    removal — all three requests land in one ``apply``.
    """
    factory = _seed_two_texts()
    hub_display = factory.display
    writer = HubSceneWriter(hub_display)

    result = writer.apply(
        SceneScope(Scope.in_process(_OWNER), _SCENE),
        [
            {"id": str(_ELEM_ID), "set": {"content": "patched"}},
            {"id": "ghost", "remove": True},
            {"id": str(_SECOND_ID), "remove": True},
        ],
    )

    assert isinstance(result, WriteAccepted)
    # The field patch committed.
    patched = hub_display.resolve(_SCENE, _ELEM_ID)
    assert isinstance(patched, TextElement)
    assert patched.content == "patched"
    # The present removal evicted t2.
    with pytest.raises(UnknownElementError):
        hub_display.resolve(_SCENE, _SECOND_ID)


def test_remove_absent_element_is_idempotent_no_op() -> None:
    """A remove of an un-installed id is accepted; the store is untouched."""
    factory = _seed_one_text()
    hub_display = factory.display
    writer = HubSceneWriter(hub_display)

    result = writer.apply(
        SceneScope(Scope.in_process(_OWNER), _SCENE), [{"id": "ghost", "remove": True}]
    )

    assert isinstance(result, WriteAccepted)
    # The installed element survives, and the absent target stays absent.
    stored = hub_display.resolve(_SCENE, _ELEM_ID)
    assert isinstance(stored, TextElement)
    with pytest.raises(UnknownElementError):
        hub_display.resolve(_SCENE, ElementId("ghost"))


def test_a_patch_only_client_keeps_its_lease_and_ownership_past_its_ttl() -> None:
    """A show-once-then-patch-only client must not self-reap mid-write.

    ``HubSceneWriter.apply`` is the ``update`` tool's write path; before
    this fix it never renewed its own caller, so a client that shows once
    and then only patches stopped renewing entirely -- the next lease-
    lapsed sweep (the background timer, or another connection's write)
    reaped it and released its scene ownership out from under an active
    writer. Each patch here advances the clock past the unidentified
    session's lease and is followed by a live reap sweep, matching a
    timer tick between calls; the client must survive every one.
    """
    clock = _Clock()
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), clock=clock)
    hub_display = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    lifecycle.arrive(_OWNER, UNOBSERVED)
    text = TextElement(id=str(_ELEM_ID), content="hello")
    hub_display.apply(
        Scope.in_process(_OWNER),
        AddElement(scene_id=_SCENE, element=text, parent_id=None),
    )
    writer = HubSceneWriter(hub_display)

    for i in range(3):
        clock.advance(1801.0)  # past the 1800s unidentified-session lease
        result = writer.apply(
            SceneScope(Scope.in_process(_OWNER), _SCENE),
            [{"id": str(_ELEM_ID), "set": {"content": f"patch-{i}"}}],
        )
        assert isinstance(result, WriteAccepted)
        assert lifecycle.depart_lapsed(frozenset()) == frozenset()

    assert clients.session_of(_OWNER) is not None
    patched = hub_display.resolve(_SCENE, _ELEM_ID)
    assert isinstance(patched, TextElement)
    assert patched.content == "patch-2"


def test_remove_owned_by_another_connection_is_rejected() -> None:
    """A remove of an installed element owned by another connection fails loud."""
    factory = _seed_one_text()
    hub_display = factory.display
    lifecycle = factory.lifecycle
    lifecycle.arrive(_OTHER, UNOBSERVED)
    writer = HubSceneWriter(hub_display)

    result = writer.apply(
        SceneScope(Scope.in_process(_OTHER), _SCENE),
        [{"id": str(_ELEM_ID), "remove": True}],
    )

    assert isinstance(result, WriteRejected)
    # The rejection leaves the owned element in place.
    stored = hub_display.resolve(_SCENE, _ELEM_ID)
    assert isinstance(stored, TextElement)
