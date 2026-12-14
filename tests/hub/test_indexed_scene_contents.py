"""IndexedSceneContents reads and re-owns scene contents from the real stores."""

from __future__ import annotations

from typing import Self, final

from punt_lux.hub.element_index import ElementIndex
from punt_lux.hub.indexed_scene_contents import IndexedSceneContents
from punt_lux.hub.owner import Owner
from punt_lux.hub.owner_tracker import OwnerTracker
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.element import Element
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.ids import ElementId, SceneId

_ME = ConnectionId("me")
_OTHER = ConnectionId("other")
_S1 = SceneId("s1")
_S2 = SceneId("s2")
_GONE = SceneId("gone")
_A = ElementId("a")
_B = ElementId("b")


def _text(element_id: ElementId) -> Element:
    return TextElement(id=str(element_id), content="")


@final
class _Stores:
    """The real index and owner tracker, with a helper to install owned roots."""

    index: ElementIndex
    owners: OwnerTracker
    contents: IndexedSceneContents
    __slots__ = ("contents", "index", "owners")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.index = ElementIndex()
        self.owners = OwnerTracker()
        self.contents = IndexedSceneContents(self.index, self.owners)
        return self

    def install(
        self,
        scene_id: SceneId,
        element_id: ElementId,
        owner: ConnectionId | None,
    ) -> Element:
        element = _text(element_id)
        self.index.install_root(scene_id, element_id, element)
        if owner is not None:
            self.owners.record(scene_id, element_id, Owner(owner))
        return element


def test_a_scene_with_a_root_holds_roots() -> None:
    stores = _Stores()
    stores.install(_S1, _A, _ME)

    assert stores.contents.holds_roots(_S1)


def test_a_scene_that_no_longer_exists_holds_no_roots() -> None:
    assert not _Stores().contents.holds_roots(_GONE)


def test_elements_owned_by_groups_one_connections_elements_by_scene() -> None:
    stores = _Stores()
    first = stores.install(_S1, _A, _ME)
    second = stores.install(_S2, _B, _ME)
    stores.install(_S1, ElementId("theirs"), _OTHER)

    owned = stores.contents.elements_owned_by(_ME)

    assert owned == {_S1: {_A: first}, _S2: {_B: second}}


def test_a_connection_that_owns_nothing_owns_no_elements() -> None:
    stores = _Stores()
    stores.install(_S1, _A, _OTHER)

    assert not stores.contents.elements_owned_by(_ME)


def test_adopt_gives_an_unowned_live_element_to_the_owner() -> None:
    stores = _Stores()
    element = stores.install(_S1, _A, None)

    stores.contents.adopt(_S1, {_A: element}, Owner(_ME))

    assert stores.owners.get(_S1, _A) == Owner(_ME)


def test_adopt_leaves_an_element_another_connection_owns_with_it() -> None:
    stores = _Stores()
    element = stores.install(_S1, _A, _OTHER)

    stores.contents.adopt(_S1, {_A: element}, Owner(_ME))

    assert stores.owners.get(_S1, _A) == Owner(_OTHER)


def test_adopt_skips_an_element_removed_since() -> None:
    stores = _Stores()
    element = stores.install(_S1, _A, None)
    stores.index.discard(_S1, _A)

    stores.contents.adopt(_S1, {_A: element}, Owner(_ME))

    assert stores.owners.get(_S1, _A) is None


def test_adopt_skips_an_id_installed_again_as_a_different_element() -> None:
    stores = _Stores()
    held = stores.install(_S1, _A, None)
    stores.index.discard(_S1, _A)
    stores.install(_S1, _A, None)

    stores.contents.adopt(_S1, {_A: held}, Owner(_ME))

    assert stores.owners.get(_S1, _A) is None


def test_adopt_in_a_scene_that_no_longer_exists_records_nothing() -> None:
    stores = _Stores()
    element = stores.install(_S1, _A, None)

    stores.contents.adopt(_GONE, {_A: element}, Owner(_ME))

    assert stores.owners.get(_GONE, _A) is None
