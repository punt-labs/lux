"""Collect and validate region selections for the current canvas only."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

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
    """Bind the current set of legal values to one draw element."""

    _UNHEARD: ClassVar[str] = (
        "regions need a click handler, or a click does nothing: add "
        '"handlers": [{"event": "click", "factory": "noop", "wrap": '
        '[{"decorator": "publish", "topics": ["<topic>"]}]}] to the drawing '
        'in show (a drawing has no "publish" field), or remove its regions'
    )

    __slots__ = ("_generation", "_id", "_regions", "_revision")
    _revision: int
    _generation: int
    _id: ElementId
    _regions: tuple[DrawRegion, ...]

    def __new__(
        cls,
        name: str,
        regions: tuple[DrawRegion, ...],
        generation: int = 0,
        revision: int = 0,
    ) -> Self:
        DrawRegion.require_disjoint(regions)
        self = super().__new__(cls)
        self._id = ElementId(name)
        self._regions = regions
        self._generation = generation
        self._revision = revision
        return self

    def __getnewargs__(self) -> tuple[str, tuple[DrawRegion, ...], int, int]:
        """Supply the binding for independent scene snapshots."""
        return self._id, self._regions, self._generation, self._revision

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
        """Reject a target a resize would clip, or that no handler would hear."""
        clipped = tuple(
            f"region {region.id!r} must fit inside the canvas"
            for region in self._regions
            if not canvas.holds(region)
        )
        heard = not self._regions or listeners(ValueChanged) > 0
        deaf = () if heard else (self._UNHEARD,)
        return tuple(
            ValidationError(self._id, "draw", message) for message in clipped + deaf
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
        """Refuse a stale, unknown or non-string target before any handler runs."""
        region = next(
            (r for r in self._regions if self.wire_value(r.id) == value), None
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
