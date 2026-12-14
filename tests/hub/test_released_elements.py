"""ReleasedElements gathers a departed owner's elements until take or forget."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.owner import Owner
from punt_lux.hub.released_elements import ReleasedElements
from punt_lux.hub.scene_presentation import ScenePresentationRegistry
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.frame_ending import FrameEnding
from punt_lux.wire.model.ids import ElementId, SceneId
from punt_lux.wire.model.scene_presentation import ScenePresentation

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.element import Element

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

    _owned: dict[tuple[SceneId, ConnectionId], dict[ElementId, Element]]
    queries: int
    __slots__ = ("_owned", "queries")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._owned = {}
        self.queries = 0
        return self

    def give(
        self, scene_id: SceneId, connection_id: ConnectionId, *ids: ElementId
    ) -> None:
        self._owned[(scene_id, connection_id)] = {
            i: TextElement(id=str(i), content="") for i in ids
        }

    def holds_roots(self, scene_id: SceneId) -> bool:
        _ = scene_id
        return True

    def elements_owned_by(
        self, connection_id: ConnectionId
    ) -> Mapping[SceneId, Mapping[ElementId, Element]]:
        self.queries += 1
        return {
            scene: held
            for (scene, owner), held in self._owned.items()
            if owner == connection_id
        }

    def adopt(
        self, scene_id: SceneId, held: Mapping[ElementId, Element], owner: Owner
    ) -> None:
        _ = (scene_id, held, owner)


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

    memory.remember(["f"], _ME)

    taken = memory.take("f")

    assert {scene: set(held) for scene, held in taken.items()} == {
        _S1: {_A},
        _S2: {_B},
    }


def test_gathering_asks_the_scenes_once_however_many_scenes_the_frame_has() -> None:
    contents = _Contents()
    contents.give(_S1, _ME, _A)
    contents.give(_S2, _ME, _B)
    memory = _memory(contents)

    memory.remember(["f"], _ME)

    assert contents.queries == 1


def test_a_departure_from_many_frames_asks_the_scenes_once() -> None:
    contents = _Contents()
    contents.give(_S1, _ME, _A)
    contents.give(_S2, _ME, _B)
    frames = ScenePresentationRegistry()
    ending = FrameEnding(lifetime="owned")
    frames.record(_S1, ScenePresentation("f1", ending=ending))
    frames.record(_S2, ScenePresentation("f2", ending=ending))
    memory = ReleasedElements(frames, contents)

    memory.remember(["f1", "f2"], _ME)

    assert contents.queries == 1
    assert {scene: set(held) for scene, held in memory.take("f1").items()} == {
        _S1: {_A}
    }
    assert {scene: set(held) for scene, held in memory.take("f2").items()} == {
        _S2: {_B}
    }


def test_a_departure_from_no_frames_asks_the_scenes_nothing() -> None:
    contents = _Contents()
    contents.give(_S1, _ME, _A)
    memory = _memory(contents)

    memory.remember([], _ME)

    assert contents.queries == 0


def test_a_scene_outside_the_frame_is_not_gathered() -> None:
    contents = _Contents()
    contents.give(_S1, _ME, _A)
    contents.give(SceneId("elsewhere"), _ME, _B)
    memory = _memory(contents)

    memory.remember(["f"], _ME)

    assert SceneId("elsewhere") not in memory.take("f")


def test_another_connections_elements_are_not_gathered() -> None:
    contents = _Contents()
    contents.give(_S1, _ME, _A)
    contents.give(_S1, _OTHER, _B)
    memory = _memory(contents)

    memory.remember(["f"], _ME)

    assert set(memory.take("f")[_S1]) == {_A}


def test_a_second_departure_adds_to_the_entry() -> None:
    contents = _Contents()
    contents.give(_S1, _ME, _A)
    memory = _memory(contents)
    memory.remember(["f"], _ME)
    contents.give(_S1, _ME, _A, _C)

    memory.remember(["f"], _ME)

    assert set(memory.take("f")[_S1]) == {_A, _C}


def test_an_entry_is_gone_after_take() -> None:
    contents = _Contents()
    contents.give(_S1, _ME, _A)
    memory = _memory(contents)
    memory.remember(["f"], _ME)
    memory.take("f")

    assert not memory.take("f")


def test_an_entry_is_gone_after_forget() -> None:
    contents = _Contents()
    contents.give(_S1, _ME, _A)
    memory = _memory(contents)
    memory.remember(["f"], _ME)
    memory.forget("f")

    assert not memory.take("f")


def test_forgetting_an_unknown_frame_is_a_no_op() -> None:
    memory = _memory(_Contents())
    memory.forget("never")

    assert not memory.take("never")
