"""TiledFrames -- where every frame goes and which is selected, in a render pass."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.dock_bar import DOCK_BAR_HEIGHT, DockBar
from punt_lux.display.layout_driver import LayoutDriver
from punt_lux.display.replica_frame_port import ReplicaFramePort
from punt_lux.display.tiling.fit_grid import FitGrid
from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.display.tiling.tile_layout import TileLayout
from punt_lux.display.window_placement import WindowPlacement
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from contextlib import AbstractContextManager

    from punt_lux.display.content_fits import ContentFits
    from punt_lux.display.replica import Frame, SceneReplica
    from punt_lux.display.replica.address_rendering import AddressRendering
    from punt_lux.wire.model import RemoteEventHandlerInvocation

__all__ = ["TiledFrames"]


@final
class TiledFrames:
    """Own the tile layout, the selection and Fit All for one Display.

    The render loop gives it events (frames on screen, a frame raised or clicked,
    the pointer, a menu toggle) and asks it for one ``WindowPlacement`` per pass.
    Fit All is a floating-frame feature: it lays the frames out once, and only
    while tiling is off.
    """

    _layout: TileLayout
    _driver: LayoutDriver
    _scenes: SceneReplica
    _fits: ContentFits
    _fit_pending: bool
    _pass: WindowPlacement
    __slots__ = ("_driver", "_fit_pending", "_fits", "_layout", "_pass", "_scenes")

    def __new__(
        cls,
        scenes: SceneReplica,
        emit: Callable[[RemoteEventHandlerInvocation], None],
        fits: ContentFits,
    ) -> Self:
        """Build the layout over ``scenes``; ``emit`` queues a frame end for the Hub."""
        self = super().__new__(cls)
        self._layout = TileLayout(ReplicaFramePort(scenes, emit))
        self._driver = LayoutDriver(self._layout)
        self._scenes = scenes
        self._fits = fits
        self._fit_pending = False
        self._pass = WindowPlacement(
            placements={}, max_size=(0.0, 0.0), fits=fits, frames=()
        )
        return self

    @property
    def is_tiling(self) -> bool:
        """Return whether frames tile, as opposed to floating."""
        return self._layout.is_tiling

    @property
    def selected(self) -> HubScopedKey | None:  # PY-TS-14 OK: nothing may be selected
        """Return the selected frame."""
        return self._layout.selected

    @property
    def input_owner(self) -> HubScopedKey | None:  # PY-TS-14 OK: no frame may read keys
        """Return the frame typed keys reach."""
        return self._layout.input_owner

    def set_tiling(self, *, on: bool) -> None:
        """Turn tiling on or off; frames keep their place in the tree either way."""
        self._layout.set_tiling(on=on)

    def toggle_tiling(self) -> None:
        """Flip tiling, as the Windows menu does."""
        self.set_tiling(on=not self.is_tiling)

    def request_fit_all(self) -> None:
        """Lay the floating frames into the Fit All grid on the next pass."""
        self._fit_pending = True

    def raised(self, frame: HubScopedKey) -> None:
        """Select ``frame``, which a menu or the Hub brought forward."""
        self._layout.select(frame)

    def pass_for(self, frames: Sequence[Frame], imgui: Any) -> WindowPlacement:
        """Reconcile the layout with ``frames`` and place each of them for this pass."""
        region = imgui.get_content_region_avail()
        bounds = self._bounds(
            imgui.get_cursor_screen_pos(),
            region,
            docked=bool(self._scenes.docked_frames()),
        )
        keys = [HubScopedKey(f.hub, f.frame_id) for f in frames]
        self._layout.sync(keys, bounds)
        cells = self._fit_cells(keys, bounds)
        return WindowPlacement.for_pass(
            region,
            placements={k: cells.get(k) or self._layout.placement(k) for k in keys},
            frames=frames,
            fits=self._fits,
            focus_target=self._driver.focus_for(imgui),
            selected=self._layout.selected,
        )

    def begin_pass(self, frames: Sequence[Frame], imgui: Any) -> Sequence[Frame]:
        """Start a render pass and return the frames to paint, in order."""
        self._pass = self.pass_for(frames, imgui)
        return self._pass.frames

    def begin(
        self,
        frame: Frame,
        imgui: Any,
        label: str,
        *,
        p_open: bool | None,  # PY-TS-14 OK: ImGui's None means no close button
        flags: int,
    ) -> tuple[bool, bool]:
        """Place ``frame`` and begin its ImGui window for the current pass."""
        return self._pass.begin(frame, imgui, label, p_open=p_open, flags=flags)

    def keep_fitted(self, frame: Frame, imgui: Any) -> None:
        """Hold a content-fit frame to the size its content asks for."""
        self._pass.keep_fitted(frame, imgui)

    def item_width(self, frame: Frame, imgui: Any) -> AbstractContextManager[None]:
        """Return the item-width scope for ``frame``'s body in the current pass."""
        return self._pass.item_width(frame, imgui)

    def paint_dock(
        self, imgui: Any, addressing: AddressRendering, *, any_frame_hovered: bool
    ) -> None:
        """Paint the dock bar tiles leave room for, and restore a clicked pill."""
        DockBar(imgui, self._scenes, addressing).render(
            any_frame_hovered=any_frame_hovered
        )

    @staticmethod
    def _bounds(origin: Any, region: Any, *, docked: bool) -> Rect:
        """Return the area tiles fill: the region, less the dock bar when one shows."""
        dock = DOCK_BAR_HEIGHT if docked else 0.0
        return Rect(origin.x, origin.y, region.x, region.y - dock)

    def select_under_pointer(self, frame: Frame, imgui: Any) -> None:
        """Select the hovered frame on a click, or when the pointer moved onto it."""
        self._driver.select_under_pointer(frame, imgui)

    def _fit_cells(
        self, keys: Sequence[HubScopedKey], bounds: Rect
    ) -> dict[HubScopedKey, Placement]:
        """Return the Fit All cells for this pass, once, if frames are floating."""
        pending, self._fit_pending = self._fit_pending, False
        if not pending or self._layout.is_tiling:
            return {}
        grid = FitGrid(bounds).cells(keys)
        return {k: Placement(Mode.FITTED, cell) for k, cell in grid.items()}
