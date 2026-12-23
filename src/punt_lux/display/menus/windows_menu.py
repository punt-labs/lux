"""The Windows menu: where every frame is, and the commands that move it.

Split out of :class:`~punt_lux.display.menus.own_menus.OwnMenus` because the
frames are a concern of their own. That class knows about themes, opacity and
font size — none of which has anything to say about where a window sits — and
this one knows about nothing else.

Every entry reads live state at the moment the menu is composed, so a command
goes dim according to how the workspace is right now: Collapse All wants
something on screen to send away, Expand All wants something away to bring back.

The docked-frame entries at the bottom are a way back, beside the dock pill, for
a frame whose client owns no menu of its own: an ordinary ``show()`` scene's
frame, minimized to the dock, is restored here unchanged (DES-103 decision 6).
"""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.menus.entries import MenuItem, MenuSeparator
from punt_lux.display.menus.hidden_id import MenuHiddenId
from punt_lux.display.menus.model import Submenu
from punt_lux.display.tiling.tile_action import TileAction

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from punt_lux.display.keys.key_layout import KeyLayout
    from punt_lux.display.replica.address_rendering import AddressRendering
    from punt_lux.display.replica.frame import Frame
    from punt_lux.display.window_chrome import WindowChromeCommands
    from punt_lux.wire.model.identity import HubId

__all__ = ["DockedEntries", "TileCommands", "WindowsMenu"]


_TILE_COMMANDS = (
    ("Close", TileAction.CLOSE),
    ("Focus Left", TileAction.FOCUS_LEFT),
    ("Focus Right", TileAction.FOCUS_RIGHT),
    ("Focus Up", TileAction.FOCUS_UP),
    ("Focus Down", TileAction.FOCUS_DOWN),
    ("Swap Left", TileAction.SWAP_LEFT),
    ("Swap Right", TileAction.SWAP_RIGHT),
    ("Swap Up", TileAction.SWAP_UP),
    ("Swap Down", TileAction.SWAP_DOWN),
    ("Toggle Split", TileAction.TOGGLE_SPLIT),
    ("Full Screen", TileAction.TOGGLE_FULLSCREEN),
    ("Float", TileAction.TOGGLE_FLOAT),
)


@final
class TileCommands:
    """The tile actions as menu items, each showing its chord as the shortcut."""

    _is_tiling: Callable[[], bool]
    _on_tile_action: Callable[[TileAction], None]
    _layout: KeyLayout
    __slots__ = ("_is_tiling", "_layout", "_on_tile_action")

    def __new__(
        cls,
        *,
        is_tiling: Callable[[], bool],
        on_tile_action: Callable[[TileAction], None],
        layout: KeyLayout,
    ) -> Self:
        self = super().__new__(cls)
        self._is_tiling = is_tiling
        self._on_tile_action = on_tile_action
        self._layout = layout
        return self

    def items(self) -> list[MenuItem]:
        """Build one command per tile action; all but Close are dim while floating."""
        return [
            MenuItem(
                label,
                partial(self._on_tile_action, action),
                shortcut=self._layout.shortcut_text(action),
                enabled=self._is_tiling() or action is TileAction.CLOSE,
            )
            for label, action in _TILE_COMMANDS
        ]


@final
class DockedEntries:
    """The way back for each docked frame: one reopen entry per frame."""

    _get_docked: Callable[[], Sequence[Frame]]
    _addressing: AddressRendering
    _on_raise_frame: Callable[[str, HubId], None]
    __slots__ = ("_addressing", "_get_docked", "_on_raise_frame")

    def __new__(
        cls,
        *,
        get_docked: Callable[[], Sequence[Frame]],
        addressing: AddressRendering,
        on_raise_frame: Callable[[str, HubId], None],
    ) -> Self:
        self = super().__new__(cls)
        self._get_docked = get_docked
        self._addressing = addressing
        self._on_raise_frame = on_raise_frame
        return self

    def entries(self) -> list[MenuSeparator | MenuItem]:
        """Return one entry per docked frame under a rule, or nothing if none are.

        Read from the docked list, not the flattened frame map: two Hubs can hold
        a frame under one id, and each of those frames has its own pill.
        """
        docked = list(self._get_docked())
        if not docked:
            return []
        return [MenuSeparator(), *(self._reopen_item(frame) for frame in docked)]

    def _reopen_item(self, frame: Frame) -> MenuItem:
        """Build the reopen entry, ImGui-keyed on ``(frame.hub, frame_id)``."""
        frame_id = frame.frame_id
        label = MenuHiddenId.compose(
            self._addressing.frame_title(frame), f"{frame.hub.wire_token}:{frame_id}"
        )
        return MenuItem(label, lambda: self._on_raise_frame(frame_id, frame.hub))


@final
class WindowsMenu:
    """Compose the Windows menu from the frames the display is holding."""

    _get_frames: Callable[[], Mapping[str, Frame]]
    _on_clear_all: Callable[[], None]
    _on_fit_all: Callable[[], None]
    _is_tiling: Callable[[], bool]
    _chrome: WindowChromeCommands
    _tiles: TileCommands
    _docked: DockedEntries
    __slots__ = (
        "_chrome",
        "_docked",
        "_get_frames",
        "_is_tiling",
        "_on_clear_all",
        "_on_fit_all",
        "_tiles",
    )

    def __new__(
        cls,
        *,
        get_frames: Callable[[], Mapping[str, Frame]],
        get_docked: Callable[[], Sequence[Frame]],
        addressing: AddressRendering,
        on_clear_all: Callable[[], None],
        on_fit_all: Callable[[], None],
        is_tiling: Callable[[], bool],
        on_tile_action: Callable[[TileAction], None],
        on_raise_frame: Callable[[str, HubId], None],
        chrome: WindowChromeCommands,
        layout: KeyLayout,
    ) -> Self:
        self = super().__new__(cls)
        self._get_frames = get_frames
        self._on_clear_all = on_clear_all
        self._on_fit_all = on_fit_all
        self._is_tiling = is_tiling
        self._chrome = chrome
        self._tiles = TileCommands(
            is_tiling=is_tiling, on_tile_action=on_tile_action, layout=layout
        )
        self._docked = DockedEntries(
            get_docked=get_docked, addressing=addressing, on_raise_frame=on_raise_frame
        )
        return self

    def section(self) -> Submenu:
        """Build the menu: frame layout, the docked frames, then window chrome."""
        frames = list(self._get_frames().values())
        return Submenu(
            "Windows",
            [
                *self._layout_items(frames),
                *self._docked.entries(),
                MenuSeparator(),
                MenuItem("Clear All", self._on_clear_all),
                MenuItem("Reset Size", self._chrome.reset_size),
            ],
        )

    def _layout_items(self, frames: list[Frame]) -> list[MenuItem]:
        """Build the bulk-layout commands, each dim when it has no work.

        Fit All lays floating frames out, so it is dim while tiling already places
        every frame.
        """
        return [
            *self._tiles.items(),
            MenuItem(
                "Collapse All",
                self._collapse_all,
                enabled=any(frame.is_on_screen for frame in frames),
            ),
            MenuItem(
                "Expand All",
                self._expand_all,
                enabled=any(not frame.is_on_screen for frame in frames),
            ),
            MenuItem("Fit All", self._on_fit_all, enabled=self._can_fit(frames)),
        ]

    def _can_fit(self, frames: list[Frame]) -> bool:
        """Return whether Fit All has floating frames to lay out."""
        return bool(frames) and not self._is_tiling()

    def _collapse_all(self) -> None:
        """Send every frame that is on screen to the dock."""
        for frame in self._get_frames().values():
            if frame.is_on_screen:
                frame.minimize()

    def _expand_all(self) -> None:
        """Bring every docked frame back on screen, taking no focus."""
        for frame in self._get_frames().values():
            frame.restore()
