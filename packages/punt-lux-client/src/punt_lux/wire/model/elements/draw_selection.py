"""Which regions of the current canvas take a click, and what each one shows."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.wire.model.elements.draw_marks import DrawMarks
from punt_lux.wire.model.elements.draw_region import DrawRegion
from punt_lux.wire.model.ids import ElementId
from punt_lux.wire.model.interaction import ValueChanged
from punt_lux.wire.model.interaction_errors import WrongKindError
from punt_lux.wire.model.remote_dispatch_spec import RemoteDispatchSpec
from punt_lux.wire.model.validation import ValidationError

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.wire.model.elements.draw_canvas import DrawCanvas
    from punt_lux.wire.model.ids import ClientId, SceneId


@final
class DrawSelection:
    """Bind the current set of legal values, and their marks, to one draw element."""

    _UNHEARD: ClassVar[str] = (
        "regions need a click handler, or a click does nothing: add "
        '"handlers": [{"event": "click", "factory": "noop", "wrap": '
        '[{"decorator": "publish", "topics": ["<topic>"]}]}] to the drawing '
        'in show (a drawing has no "publish" field), or remove its regions'
    )

    __slots__ = ("_generation", "_id", "_marks", "_regions", "_revision")
    _marks: DrawMarks
    _revision: int
    _generation: int
    _id: ElementId
    _regions: tuple[DrawRegion, ...]

    def __new__(
        cls,
        name: str,
        regions: tuple[DrawRegion, ...],
        *,
        marks: DrawMarks | None = None,  # absent: a canvas with no marks
        generation: int = 0,
        revision: int = 0,
    ) -> Self:
        DrawRegion.require_disjoint(regions)
        self = super().__new__(cls)
        self._id = ElementId(name)
        self._regions = regions
        self._marks = marks or DrawMarks()
        self._generation = generation
        self._revision = revision
        return self

    def __getnewargs_ex__(
        self,
    ) -> tuple[tuple[str, tuple[DrawRegion, ...]], dict[str, DrawMarks | int]]:
        """Supply the binding for independent scene snapshots."""
        return (self._id, self._regions), {
            "marks": self._marks,
            "generation": self._generation,
            "revision": self._revision,
        }

    @property
    def marks(self) -> DrawMarks:
        """Return the marks and the pick on this canvas."""
        return self._marks

    @property
    def open_regions(self) -> tuple[DrawRegion, ...]:
        """Return the targets a click may still choose."""
        return tuple(r for r in self._regions if self._marks.takes(r.id))

    def with_marks(self, marks: DrawMarks) -> DrawSelection:
        """Return this selection carrying ``marks``."""
        return DrawSelection(
            self._id,
            self._regions,
            marks=marks,
            generation=self._generation,
            revision=self._revision,
        )

    def with_regions(self, regions: tuple[DrawRegion, ...]) -> DrawSelection:
        """Return the next revision over ``regions``.

        A pick stands only while the region chosen keeps its name and place.
        """
        chosen = [r.to_dict() for r in self._regions if r.id == self._marks.picked]
        kept = any(r.to_dict() in chosen for r in regions)
        return DrawSelection(
            self._id,
            regions,
            marks=self._marks if kept else self._marks.without_pick(),
            generation=self._generation,
            revision=self._revision + 1,
        )

    @property
    def revision(self) -> int:
        """Return the current region map's revision within the showing."""
        return self._revision

    @property
    def generation(self) -> int:
        """Return the installation that owns the current region IDs."""
        return self._generation

    def stamp_show(self, generation: int) -> None:
        """Bind all targets to one Hub installation."""
        self._generation = generation

    def wire_value(self, region_id: str) -> str:
        """Keep the installation prefix on the Display-to-Hub leg only."""
        if not self._generation and not self._revision:
            return region_id
        return f"{self._generation}:{self._revision}:{region_id}"

    @property
    def regions(self) -> tuple[DrawRegion, ...]:
        """Return the immutable targets installed on this showing."""
        return self._regions

    def errors(
        self,
        canvas: DrawCanvas,
        listeners: Callable[[type[ValueChanged]], int],
    ) -> tuple[ValidationError, ...]:
        """Reject a clipped target, a deaf one, a missing mark or a made-up pick."""
        clipped = tuple(
            f"region {region.id!r} must fit inside the canvas"
            for region in self._regions
            if not canvas.holds(region)
        )
        heard = not self._regions or listeners(ValueChanged) > 0
        deaf = () if heard else (self._UNHEARD,)
        missing = self._marks.errors({region.id for region in self._regions})
        # Only a shown drawing can have been clicked.
        unshown = self._marks.picked is not None and not self._generation
        made_up = ("picked is set by a click; show may not set it",) if unshown else ()
        return tuple(
            ValidationError(self._id, "draw", message)
            for message in clipped + deaf + missing + made_up
        )

    @staticmethod
    def specs() -> tuple[RemoteDispatchSpec, ...]:
        """Keep a queued click distinct from edits to a replacement text input."""
        return (RemoteDispatchSpec(ValueChanged, "click", "region_selected"),)

    def event(
        self,
        kind: str | None,
        scene: SceneId,
        owner: ClientId,
        value: object,
    ) -> ValueChanged:
        """Refuse a stale, taken or unknown target before any handler runs."""
        region = next(
            (r for r in self.open_regions if self.wire_value(r.id) == value), None
        )
        if kind != "region_selected" or region is None:
            raise WrongKindError.of(
                scene, self._id, "a current canvas region", "invalid region selection"
            )
        return ValueChanged(
            scene_id=scene,
            element_id=self._id,
            owner_id=owner,
            value=region.id,
        )
