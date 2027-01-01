"""Frame — a named inner window holding one or more scenes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Self, final

from punt_lux.display.replica.frame_end_button import FrameEndButton
from punt_lux.display.replica.frame_heading import FrameHeading
from punt_lux.display.replica.frame_placement import FramePlacement
from punt_lux.display.replica.frame_visibility import FrameVisibility
from punt_lux.display.replica.window_hints import NO_FLAGS, WindowHints
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.terminal_origin import TerminalOrigin

_NO_ORIGIN = TerminalOrigin.none()

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model import RemoteEventHandlerInvocation
    from punt_lux.wire.model.frame_ending import EndAction
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.identity import HubId


@final
class FrameSections:
    """Keep a frame's scenes in display order with their stack folds."""

    __slots__ = ("_folded", "_order", "_scenes")
    _folded: dict[str, FrameGeneration]
    _order: list[str]
    _scenes: dict[str, SceneMessage]

    def __new__(cls, scenes: dict[str, SceneMessage], order: list[str]) -> Self:
        self = super().__new__(cls)
        self._scenes = scenes
        self._order = order
        self._folded = {}
        return self

    @property
    def scenes(self) -> dict[str, SceneMessage]:
        return self._scenes

    @property
    def order(self) -> list[str]:
        return self._order

    @order.setter
    def order(self, value: list[str]) -> None:
        self._order = value
        for departed in self._folded.keys() - value:
            del self._folded[departed]

    def is_open(self, scene_id: str) -> bool:
        """Start a new showing expanded, even when ImGui reuses its window."""
        return self._folded.get(scene_id) != self._scenes[scene_id].frame_generation

    def set_open(self, scene_id: str, *, expanded: bool) -> None:
        """Keep the reader's fold through title and content updates."""
        if expanded:
            self._folded.pop(scene_id, None)
        else:
            self._folded[scene_id] = self._scenes[scene_id].frame_generation


@final
class Frame:
    """Represent a Hub-owned workspace window and its visibility.

    Where the frame is -- on screen, docked, or put away -- is asked through the three
    predicates and moved through the three mutators; there is no flag to assign (DES-065
    R8). Visibility, active tab, and cascade slot are a composed
    :class:`FramePlacement`, not three separate fields.
    """

    _hub: HubId
    _frame_id: str
    _heading: FrameHeading
    _owner_fds: set[int]
    _sections: FrameSections
    _placement: FramePlacement
    _hints: WindowHints
    _end_button: FrameEndButton
    __slots__ = (
        "_end_button",
        "_frame_id",
        "_heading",
        "_hints",
        "_hub",
        "_owner_fds",
        "_placement",
        "_sections",
    )

    def __new__(
        cls,
        *,
        hub: HubId,
        frame_id: str,
        title: str,
        owner_fds: set[int],
        scenes: dict[str, SceneMessage],
        scene_order: list[str],
        active_tab: str | None = None,
        visibility: FrameVisibility = FrameVisibility.ON_SCREEN,
        cascade_index: int = 0,
        initial_size: tuple[int, int] | None = None,
        flags: Mapping[str, bool] = NO_FLAGS,
        layout: Literal["tab", "stack"] = "tab",
        scope_label: str | None = None,  # PY-TS-14: absence is the contract
        end_action: EndAction = "hub_remove",
        generation: FrameGeneration,
        origin: TerminalOrigin = _NO_ORIGIN,
    ) -> Self:
        self = super().__new__(cls)
        self._hub = hub
        self._frame_id = frame_id
        self._heading = FrameHeading(title, scope_label)
        self._owner_fds = owner_fds
        self._sections = FrameSections(scenes, scene_order)
        self._placement = FramePlacement(
            visibility=visibility, active_tab=active_tab, cascade_index=cascade_index
        )
        self._hints = WindowHints(initial_size, flags, layout, origin)
        self._end_button = FrameEndButton(end_action, generation)
        return self

    @property
    def hub(self) -> HubId:
        return self._hub

    @property
    def frame_id(self) -> str:
        return self._frame_id

    @property
    def key(self) -> HubScopedKey:
        """Return what names this frame among every Hub's frames."""
        return HubScopedKey(self._hub, self._frame_id)

    @property
    def cascade_index(self) -> int:
        return self._placement.cascade_index

    @property
    def hints(self) -> WindowHints:
        """The window's creation hints: flags, layout and origin."""
        return self._hints

    @hints.setter
    def hints(self, value: WindowHints) -> None:
        self._hints = value

    @property
    def end_button(self) -> FrameEndButton:
        """The frame's close button: whether it is offered and what it sends."""
        return self._end_button

    def end_request(self) -> RemoteEventHandlerInvocation:
        """Return the close-button press as the event that asks this frame's Hub.

        Raises:
            ValueError: the frame offers no close button or holds no scene.
        """
        return self._end_button.request(
            self._frame_id, self._sections.order, self._hub.wire_token
        )

    @property
    def owner_fds(self) -> set[int]:
        return self._owner_fds

    @property
    def sections(self) -> FrameSections:
        return self._sections

    @property
    def scenes(self) -> dict[str, SceneMessage]:
        return self._sections.scenes

    @property
    def scene_order(self) -> list[str]:
        return self._sections.order

    @scene_order.setter
    def scene_order(self, value: list[str]) -> None:
        self._sections.order = value

    @property
    def heading(self) -> FrameHeading:
        """What the window is called: its title and its owner's scope label."""
        return self._heading

    @property
    def active_tab(self) -> str | None:
        return self._placement.active_tab

    @active_tab.setter
    def active_tab(self, value: str | None) -> None:
        self._placement.active_tab = value

    @property
    def visibility(self) -> FrameVisibility:
        return self._placement.visibility

    @property
    def is_on_screen(self) -> bool:
        return self._placement.is_on_screen

    @property
    def is_docked(self) -> bool:
        """Whether the frame is in the dock bar, carrying a pill."""
        return self._placement.is_docked

    def minimize(self) -> None:
        """Put the frame in the dock: not painted, but still carrying a pill."""
        self._placement.minimize()

    def restore(self) -> None:
        """Bring the frame back on screen from the dock."""
        self._placement.restore()

    def presentation(self) -> dict[str, object]:
        """Return this frame's Display-owned facts, keyed like ``FramePresentation``."""
        return {
            "frame_id": self._frame_id,
            "visibility": self._placement.visibility.value,
            "active_tab": self._placement.active_tab,
            "cascade_index": self._placement.cascade_index,
        }
