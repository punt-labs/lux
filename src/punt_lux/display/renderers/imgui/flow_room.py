"""Flow -- where each element of an arrived scene sits among its siblings."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Self

from punt_lux.display.replica.element_walk import SceneTreeWalk
from punt_lux.wire.model.elements.dialog import DialogElement
from punt_lux.wire.model.elements.group import GroupElement
from punt_lux.wire.model.elements.modal import ModalElement
from punt_lux.wire.model.elements.separator import SeparatorElement
from punt_lux.wire.model.elements.split_pane import SplitPaneElement
from punt_lux.wire.model.elements.tab_bar import TabBarElement
from punt_lux.wire.model.elements.window import WindowElement
from punt_lux.wire.model.validation_walk import HasChildElements

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

__all__ = ["Flow", "Placed"]

# Kinds painted over their surroundings rather than among them.
_FLOATING = (WindowElement, DialogElement, ModalElement)

# How a run of siblings lays out: one below the other, one beside the other, or
# each in a window of its own as the two panes of a split are.
type _Arrangement = Literal["stack", "columns", "panes"]

# A run of stacked siblings, and which of them leads to the element.
type _Run = tuple[Sequence[object], int]


@dataclass(frozen=True, slots=True)
class Placed:
    """One element of a scene and what is stacked with it, at every level."""

    element: object
    is_last: bool  # nothing is painted after it
    stacked: tuple[_Run, ...]
    is_in_columns: bool

    def ids_after(self) -> tuple[frozenset[str], ...]:
        """Return the ids stacked after it, one set for each level that has any."""
        walk = SceneTreeWalk()
        levels = (walk.ids_of(run[index + 1 :]) for run, index in self.stacked)
        return tuple(ids for ids in levels if ids)

    def unnamed_rules_after(self) -> int:
        """Count the separators after it that no painted rect spans.

        A separator without an id records no geometry, so one at either end of
        what follows lies outside the rects of its neighbours.
        """
        total = 0
        for run, index in self.stacked:
            named = [
                not (isinstance(elem, SeparatorElement) and not elem.id)
                for elem in run[index + 1 :]
            ]
            if True in named:
                total += named.index(True) + named[::-1].index(True)
            else:
                total += len(named)
        return total

    @property
    def stands_alone(self) -> bool:
        """Return whether nothing is stacked above or below it."""
        return all(len(run) == 1 for run, _ in self.stacked)

    def stacks_with(self, kind: type) -> bool:
        """Return whether an element of ``kind`` is stacked above or below it."""
        walk = SceneTreeWalk()
        return any(
            walk.contains([*run[:index], *run[index + 1 :]], kind)
            for run, index in self.stacked
        )


@dataclass(frozen=True, slots=True)
class Flow:
    """A run of siblings: whether anything follows it, and how it lays out.

    A tab bar paints one tab at a time, so each tab is a flow of its own.
    """

    is_last: bool
    arrangement: _Arrangement
    stacked: tuple[_Run, ...]
    is_in_columns: bool

    @classmethod
    def of_scene(cls) -> Self:
        """Return the flow of a scene's own elements."""
        return cls(is_last=True, arrangement="stack", stacked=(), is_in_columns=False)

    def walk(self, elements: Sequence[object]) -> Iterator[Placed]:
        """Yield every element under ``elements``, placed, in paint order."""
        for index, elem in enumerate(elements):
            is_last = self.is_last and (
                self.arrangement == "columns" or index == len(elements) - 1
            )
            flow, stacked = self._place(elements, index)
            yield Placed(elem, is_last, stacked, flow.is_in_columns)
            yield from flow._walk_below(elem, is_last=is_last, stacked=stacked)

    def _place(
        self, run: Sequence[object], index: int
    ) -> tuple[Self, tuple[_Run, ...]]:
        """Return the flow run[index] belongs to and what it is stacked in."""
        # A floating element takes no room where it is listed, and a pane is a
        # window of its own: what either holds is a flow of its own.
        if isinstance(run[index], _FLOATING) or self.arrangement == "panes":
            return type(self)(self.is_last, "stack", (), is_in_columns=False), ()
        if self.arrangement != "stack":
            return self, self.stacked
        unfloated = [elem for elem in run if not isinstance(elem, _FLOATING)]
        floating = sum(isinstance(elem, _FLOATING) for elem in run[:index])
        return self, (*self.stacked, (unfloated, index - floating))

    @staticmethod
    def _arrangement_of(elem: HasChildElements) -> _Arrangement:
        """Return how elem lays its children out."""
        if isinstance(elem, GroupElement) and elem.layout == "columns":
            return "columns"
        # A split that lost a pane paints as plain rows.
        if isinstance(elem, SplitPaneElement) and len(elem.child_elements()) == 2:
            return "panes"
        return "stack"

    def _walk_below(
        self, elem: object, *, is_last: bool, stacked: tuple[_Run, ...]
    ) -> Iterator[Placed]:
        if isinstance(elem, TabBarElement):
            for tab in elem.tabs:
                flow = type(self)(is_last, "stack", stacked, self.is_in_columns)
                yield from flow.walk(tab.children)
        elif isinstance(elem, HasChildElements):
            children = elem.child_elements()
            arrangement = self._arrangement_of(elem)
            in_columns = self.is_in_columns or arrangement == "columns"
            flow = type(self)(is_last, arrangement, stacked, in_columns)
            yield from flow.walk(children)
