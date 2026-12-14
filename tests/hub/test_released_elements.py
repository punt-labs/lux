"""ReleasedElements gathers a departed owner's elements until take or forget."""

from __future__ import annotations

from typing import Self, final

from punt_lux.hub.owner import Owner
from punt_lux.hub.released_elements import ReleasedElements
from punt_lux.hub.scene_presentation import ScenePresentationRegistry
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.frame_ending import FrameEnding
from punt_lux.wire.model.ids import ElementId, SceneId
from punt_lux.wire.model.scene_presentation import ScenePresentation

_ME = ConnectionId("me")
_OTHER = ConnectionId("other")
_S1 = SceneId("s1")
_S2 = SceneId("s2")
_A = ElementId("a")
_B = ElementId("b")
_C = ElementId("c")


@final
class _Contents:
    """Scene contents whose per-connection ownership the test sets."""

    _owned: dict[tuple[SceneId, ConnectionId], frozenset[ElementId]]
    __slots__ = ("_owned",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._owned = {}
        return self

    def give(
        self, scene_id: SceneId, connection_id: ConnectionId, *ids: ElementId
    ) -> None:
        self._owned[(scene_id, connection_id)] = frozenset(ids)

    def holds_roots(self, scene_id: SceneId) -> bool:
        _ = scene_id
        return True

    def owned_elements(
        self, scene_id: SceneId, connection_id: ConnectionId
    ) -> frozenset[ElementId]:
        return self._owned.get((scene_id, connection_id), frozenset())

    def adopt(
        self, scene_id: SceneId, element_ids: frozenset[ElementId], owner: Owner
    ) -> None:
        _ = (scene_id, element_ids, owner)


def _memory(contents: _Contents) -> ReleasedElements:
    frames = ScenePresentationRegistry()
    ending = FrameEnding(lifetime="owned")
    for scene in (_S1, _S2):
        frames.record(scene, ScenePresentation("f", ending=ending))
    return ReleasedElements(frames, contents)


def test_remember_gathers_the_owners_elements_in_every_scene_of_the_frame() -> None:
    contents = _Contents()
    contents.give(_S1, _ME, _A)
    contents.give(_S2, _ME, _B)
    memory = _memory(contents)

    memory.remember("f", _ME)

    assert memory.take("f") == {_S1: frozenset({_A}), _S2: frozenset({_B})}


def test_another_connections_elements_are_not_gathered() -> None:
    contents = _Contents()
    contents.give(_S1, _ME, _A)
    contents.give(_S1, _OTHER, _B)
    memory = _memory(contents)

    memory.remember("f", _ME)

    assert memory.take("f")[_S1] == frozenset({_A})


def test_a_second_departure_adds_to_the_entry() -> None:
    contents = _Contents()
    contents.give(_S1, _ME, _A)
    memory = _memory(contents)
    memory.remember("f", _ME)
    contents.give(_S1, _ME, _A, _C)

    memory.remember("f", _ME)

    assert memory.take("f")[_S1] == frozenset({_A, _C})


def test_an_entry_is_gone_after_take() -> None:
    contents = _Contents()
    contents.give(_S1, _ME, _A)
    memory = _memory(contents)
    memory.remember("f", _ME)
    memory.take("f")

    assert not memory.take("f")


def test_an_entry_is_gone_after_forget() -> None:
    contents = _Contents()
    contents.give(_S1, _ME, _A)
    memory = _memory(contents)
    memory.remember("f", _ME)
    memory.forget("f")

    assert not memory.take("f")


def test_forgetting_an_unknown_frame_is_a_no_op() -> None:
    memory = _memory(_Contents())
    memory.forget("never")

    assert not memory.take("never")
