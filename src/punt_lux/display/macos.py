"""Set up the Lux display as a macOS application.

It sets ``NSApplicationActivationPolicyRegular`` so the OS gives the display a
Dock icon and lists it in Cmd-Tab, as is standard for an app with a window and no
menubar entry. It also starts watching Option chords for the terminals.
"""

from __future__ import annotations

import logging
import platform
from typing import Any

from punt_lux.display.keys.mac_option_chords import MacOptionChords

logger = logging.getLogger(__name__)


def start_as_mac_app() -> None:
    """Appear in the Dock, and make Option Alt in terminals. No-op off a Mac.

    Must be called after NSApplication has been initialized (from the ImGui
    ``post_init`` callback).
    """
    set_regular_activation_policy()
    MacOptionChords.watch()


def set_regular_activation_policy() -> None:
    """Apply ``NSApplicationActivationPolicyRegular`` on macOS.

    Must be called after NSApplication has been initialized (from the ImGui
    ``post_init`` callback). No-op on non-Darwin platforms. Failure is logged
    at warning level — silent failure would leave the window with no Dock
    icon on macOS with no signal to anyone.
    """
    if platform.system() != "Darwin":
        return
    try:
        import AppKit as _AppKit  # type: ignore[import-untyped,import-not-found] # pyright: ignore[reportMissingImports]

        _ak: Any = _AppKit  # PY-TS-9: AppKit is an untyped pyobjc shim.
        _ak.NSApplication.sharedApplication().setActivationPolicy_(
            _ak.NSApplicationActivationPolicyRegular
        )
    except (ImportError, AttributeError, RuntimeError) as exc:
        logger.warning(
            "macOS Regular activation policy not applied (%s); "
            "the display window may lack a Dock icon",
            exc,
        )
