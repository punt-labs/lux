"""RememberedChrome -- window commands whose Always on Top choice is saved."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

if TYPE_CHECKING:
    from punt_lux.display.settings.choice import Choice
    from punt_lux.display.window_chrome import WindowChromeCommands

__all__ = ["RememberedChrome"]


@final
class RememberedChrome:
    """Keep what the person chose for Always on Top across restarts.

    The checkmark shows the saved choice, whether or not the window manager
    honours it.
    """

    _chrome: WindowChromeCommands
    _on_top: Choice[bool]
    __slots__ = ("_chrome", "_on_top")

    def __new__(cls, chrome: WindowChromeCommands, on_top: Choice[bool]) -> Self:
        self = super().__new__(cls)
        self._chrome = chrome
        self._on_top = on_top
        return self

    def configure(self, params: Any) -> None:  # hello_imgui has no type stubs
        """Ask for the chosen stacking before the window is created."""
        params.app_window_params.top_most = self._on_top.value

    def top_most(self) -> bool:
        """Return whether the person chose to keep the window above others."""
        return self._on_top.value

    def set_top_most(self, *, on: bool) -> None:
        """Keep the choice, then apply it to the window."""
        self._on_top.choose(on)
        self._chrome.set_top_most(on=on)

    def quit(self) -> None:
        """Ask the application to exit after this frame."""
        self._chrome.quit()
