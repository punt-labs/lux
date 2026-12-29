"""MacOptionChords -- give a terminal the plain character of an Option chord."""

from __future__ import annotations

import logging
import platform
from importlib import import_module
from typing import Any, Self, final

from punt_lux.display.keys.option_key import OptionKey

__all__ = ["MacOptionChords"]

logger = logging.getLogger(__name__)


@final
class MacOptionChords:
    """Rewrite Option chords before macOS turns them into characters.

    macOS makes Option+B an integral sign, and holds Option+E as an accent for
    the next letter. Neither can be undone afterwards, so where Option is Alt in
    a terminal the window is handed the same key press without Option. ImGui
    follows the Option key itself, so the chord still arrives as Alt.
    """

    # PY-TS-9: AppKit has no type stubs, and its events are Objective-C objects.
    _appkit: Any
    _option: OptionKey
    __slots__ = ("_appkit", "_option")

    def __new__(cls, appkit: Any, option: OptionKey) -> Self:
        self = super().__new__(cls)
        self._appkit = appkit
        self._option = option
        return self

    @classmethod
    def watch(cls) -> None:
        """Rewrite this process's Option chords from now on; do nothing off a Mac.

        A Mac without AppKit's Python binding keeps Option for typing characters.
        """
        if platform.system() != "Darwin":
            return
        try:
            appkit = import_module("AppKit")
        except ImportError as exc:
            logger.warning("Option is not Alt in terminals (%s)", exc)
            return
        appkit.NSEvent.addLocalMonitorForEventsMatchingMask_handler_(
            appkit.NSEventMaskKeyDown, cls(appkit, OptionKey.shared()).rewritten
        )

    def rewritten(self, event: Any) -> Any:
        """Return the key press the window should get in place of ``event``."""
        flags = event.modifierFlags()
        if not flags & self._appkit.NSEventModifierFlagOption:
            return event
        window = event.window()
        context = window and window.contentView().inputContext()
        if not context:
            return event
        self._option.strike(context.selectedKeyboardInputSource() or "")
        others = (
            self._appkit.NSEventModifierFlagCommand
            | self._appkit.NSEventModifierFlagControl
        )
        if flags & others or not self._option.is_alt_in_terminal:
            return event
        return self._without_option(event, flags)

    def _without_option(self, event: Any, flags: int) -> Any:
        flags &= ~self._appkit.NSEventModifierFlagOption
        # A press built from its characters never starts an accent, so the plain
        # grave of the U.S. International layout does not either.
        build = (
            "keyEventWithType_location_modifierFlags_timestamp_windowNumber_context_"
            "characters_charactersIgnoringModifiers_isARepeat_keyCode_"
        )
        return getattr(self._appkit.NSEvent, build)(
            event.type(),
            event.locationInWindow(),
            flags,
            event.timestamp(),
            event.windowNumber(),
            None,
            event.charactersByApplyingModifiers_(flags) or "",
            event.charactersIgnoringModifiers() or "",
            event.isARepeat(),
            event.keyCode(),
        )
