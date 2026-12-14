"""ElementIndex — ``(scene_id, element_id) → Element`` lookup table.

The Hub-side ``O(1)`` index of every installed Element. Scoped per
scene; a missing scene and a missing element raise distinct lookup
errors so the caller can distinguish ``unknown scene`` from
``element not in scene``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.element import Element as WireElement
from punt_lux.wire.model.element_identity import ElementIdentity, HasId
from punt_lux.wire.model.ids import ElementId, SceneId

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["ElementIndex", "UnknownElementError", "UnknownSceneError"]

# Anonymous elements (empty id) carry no name to key on and several may repeat
# in one scene, so each is stored under a synthesized handle from this reserved
# namespace and never overwrites another. The leading NUL cannot collide with a
# realistic agent-supplied id (``ElementId`` is an unvalidated ``NewType(str)``).
_ANON_KEY_PREFIX = "\x00lux-anon:"


@final
class UnknownSceneError(LookupError):
    """Raised when ``lookup`` targets a scene that has never been added."""

    _scene_id: SceneId

    def __new__(cls, *args: object) -> Self:
        match args:
            case (str() as scene_id,):
                pass
            case _:
                msg = f"{cls.__name__} takes (scene_id: str), got {args!r}"
                raise TypeError(msg)
        error = super().__new__(cls, *args)
        error._scene_id = SceneId(scene_id)
        return error

    @classmethod
    def of(cls, scene_id: SceneId) -> Self:
        """Return the error for the scene that was never added."""
        return cls(scene_id)

    @property
    def scene_id(self) -> SceneId:
        """The scene that was never added."""
        return self._scene_id

    def __str__(self) -> str:
        return f"unknown scene: {self._scene_id!r}"


@final
class UnknownElementError(LookupError):
    """Raised when ``lookup`` targets an element that is not in the index."""

    _scene_id: SceneId
    _element_id: ElementId

    def __new__(cls, *args: object) -> Self:
        match args:
            case (str() as scene_id, str() as element_id):
                pass
            case _:
                msg = f"{cls.__name__} takes (scene_id, element_id), got {args!r}"
                raise TypeError(msg)
        error = super().__new__(cls, *args)
        error._scene_id = SceneId(scene_id)
        error._element_id = ElementId(element_id)
        return error

    @classmethod
    def of(cls, scene_id: SceneId, element_id: ElementId) -> Self:
        """Return the error for the element missing from ``scene_id``."""
        return cls(scene_id, element_id)

    @property
    def scene_id(self) -> SceneId:
        """The scene that was searched."""
        return self._scene_id

    @property
    def element_id(self) -> ElementId:
        """The element that is not in it."""
        return self._element_id

    def __str__(self) -> str:
        return f"unknown element: {self._element_id!r} in scene {self._scene_id!r}"


@final
class ElementIndex:
    """``(scene_id, element_id) → Element`` mapping.

    Holds the per-scene element store: ``install_root`` and ``install_child``
    write, ``lookup`` reads or raises a typed lookup error.

    Roots and children share one per-scene store so ``lookup`` reaches a
    buried child by key; a parallel insertion-ordered set of root keys
    remembers which entries are roots, so ``scene_roots`` returns exactly
    the top level without hoisting children to siblings on a re-push. A
    named element keys on its own id, an anonymous one on a synthesized
    handle; every install returns the key it assigned so the Hub's parallel
    maps track the same handle.
    """

    _by_scene: dict[SceneId, dict[ElementId, WireElement]]
    _roots_by_scene: dict[SceneId, dict[ElementId, None]]
    _anon_seq: int
    __slots__ = ("_anon_seq", "_by_scene", "_roots_by_scene")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._by_scene = {}
        self._roots_by_scene = {}
        self._anon_seq = 0
        return self

    def install_root(
        self,
        scene_id: SceneId,
        element_id: ElementId,
        element: WireElement,
    ) -> ElementId:
        """Install ``element`` as a scene-root; return the key it was stored under.

        An anonymous element keys on a fresh synthesized handle so repeated
        anonymous roots never collide.
        """
        key = self._allocate_key(element_id, element)
        self._by_scene.setdefault(scene_id, {})[key] = element
        self._roots_by_scene.setdefault(scene_id, {})[key] = None
        return key

    def install_child(
        self,
        scene_id: SceneId,
        parent_id: ElementId,
        element: WireElement,
    ) -> ElementId:
        """Install ``element`` under ``parent_id``; return the key it was stored under.

        Raises ``UnknownSceneError`` if the scene is unknown and
        ``UnknownElementError`` if ``parent_id`` is not yet indexed. An
        anonymous child keys on a fresh synthesized handle so repeats never
        collide; it lands in the shared store for ``lookup`` but is never a root.
        """
        scene = self._by_scene.get(scene_id)
        if scene is None:
            raise UnknownSceneError.of(scene_id)
        if parent_id not in scene:
            raise UnknownElementError.of(scene_id, parent_id)
        key = self._allocate_key(ElementId(element.id), element)
        scene[key] = element
        return key

    def _allocate_key(self, element_id: ElementId, element: WireElement) -> ElementId:
        """Return the store key for ``element`` — its id, or a fresh anon handle.

        An anonymous element keys on a per-index-unique handle from the
        reserved namespace, so two in one scene never share a slot.
        """
        if not ElementIdentity.of(element).is_anonymous:
            return element_id
        key = ElementId(f"{_ANON_KEY_PREFIX}{self._anon_seq}")
        self._anon_seq += 1
        return key

    def lookup(self, scene_id: SceneId, element_id: ElementId) -> WireElement:
        """Return the indexed Element or raise the matching lookup error."""
        scene = self._by_scene.get(scene_id)
        if scene is None:
            raise UnknownSceneError.of(scene_id)
        element = scene.get(element_id)
        if element is None:
            raise UnknownElementError.of(scene_id, element_id)
        return element

    def scene_of(self, element: HasId) -> SceneId | None:
        """Return the scene that holds ``element`` itself; ``None`` if none does.

        Identity, not id: a same-named element of another scene is not this one.
        A named element is one keyed probe per scene; an anonymous one, stored
        under a synthesized handle, is found by scanning. ``None`` is the answer,
        not an error: whether an element is installed anywhere is the question.
        """
        key = ElementId(element.id)
        named = not ElementIdentity.of(element).is_anonymous
        for scene_id, scene in self._by_scene.items():
            if (
                scene.get(key) is element
                if named
                else any(held is element for held in scene.values())
            ):
                return scene_id
        return None

    def contains(self, scene_id: SceneId, element_id: ElementId) -> bool:
        """Return whether ``element_id`` is installed — ``lookup`` without a raise."""
        scene = self._by_scene.get(scene_id)
        return scene is not None and element_id in scene

    def retained(
        self, scene_id: SceneId, held: Mapping[ElementId, WireElement]
    ) -> dict[ElementId, WireElement]:
        """Return the entries of ``held`` the scene still holds, as those objects.

        Identity, not id: an element removed and installed again under the same id
        is a different object, so it is not retained.
        """
        scene = self._by_scene.get(scene_id, {})
        return {eid: el for eid, el in held.items() if scene.get(eid) is el}

    def scene_roots(self, scene_id: SceneId) -> list[WireElement]:
        """Return the scene's root elements in install order (non-removed only).

        Only ``install_root`` entries are returned; children share the store
        for ``lookup`` but never appear here, so a re-push cannot flatten the
        tree by hoisting a child to a top-level sibling.
        """
        return [elem for _key, elem in self.scene_root_items(scene_id)]

    def scene_root_items(
        self, scene_id: SceneId
    ) -> list[tuple[ElementId, WireElement]]:
        """Return each root's store key paired with its element, in install order.

        ``ChildIndex`` keys parent → child edges by the store handle, so a
        caller resolving a root's descendants must use the key, not the wire
        id: an anonymous composite root carries ``id == ""`` while its child
        edges live under the synth handle.
        """
        scene = self._by_scene.get(scene_id)
        if scene is None:
            return []
        return [
            (key, elem)
            for key in self._roots_by_scene.get(scene_id, {})
            if (elem := scene.get(key)) is not None and not self._is_removed(elem)
        ]

    def element_ids(self, scene_id: SceneId) -> tuple[ElementId, ...]:
        """Return the store key of every non-removed element, roots and children."""
        scene = self._by_scene.get(scene_id, {})
        return tuple(key for key, elem in scene.items() if not self._is_removed(elem))

    def scenes(self) -> tuple[SceneId, ...]:
        """Return every root-bearing scene key, live or since-emptied."""
        return tuple(self._roots_by_scene)

    def element_count(self, scene_id: SceneId) -> int:
        """Return the number of non-removed elements (roots and children) held."""
        scene = self._by_scene.get(scene_id)
        if scene is None:
            return 0
        return sum(1 for elem in scene.values() if not self._is_removed(elem))

    def discard(self, scene_id: SceneId, element_id: ElementId) -> None:
        """Remove an indexed element. No-op if absent.

        Index-side cleanup only — the Observer cascade unwinds parent
        composites. Clears the storage so future ``lookup`` calls fail loud,
        and drops a root from the root set so ``scene_roots`` forgets it.
        """
        if not self.contains(scene_id, element_id):
            return
        del self._by_scene[scene_id][element_id]
        self._roots_by_scene.get(scene_id, {}).pop(element_id, None)

    @staticmethod
    def _is_removed(elem: WireElement) -> bool:
        """Return True if ``elem`` is a removed ABC element.

        The ABC type is imported lazily to avoid a circular import with
        ``element_abc``; the isinstance narrows the store's wire-element union to
        the ABC type that carries the ``removed`` flag.
        """
        from punt_lux.wire.model.element_abc import Element as ElementABC

        return isinstance(elem, ElementABC) and elem.removed
