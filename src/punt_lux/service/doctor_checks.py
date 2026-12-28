"""The environment checks ``lux doctor`` reports on that are not about lux itself.

Fonts and the Claude plugin are properties of the machine, not of the display or
the Hub, and answering "is this box set up to render Unicode" takes a table of
platform paths that has no business sitting in the CLI. Each check reports through
a :class:`CheckReporter` the command supplies, so the checking and the tallying
stay apart: this decides what is true, the command decides how to show it. The
plugin id is given for the same reason — it is the CLI's to name, and lives in one
place rather than a copy here.

Every check here is advisory. A missing font degrades rendering and a missing
plugin means lux is not wired into Claude Code, but neither makes the installation
broken, so none of them is reported as required.
"""

from __future__ import annotations

import platform
import shutil
import subprocess
from pathlib import Path
from typing import Literal, Protocol, Self, final, runtime_checkable

from punt_lux.service.doctor_report import FAIL, OK, OPTIONAL

__all__ = ["CheckReporter", "EnvironmentChecks"]

# The marks a report line carries: passed, failed, or present-but-optional.


# Where each platform keeps the fonts the display needs, best first. The primary
# carries Latin plus broad Unicode; the other two only matter for symbols and Z
# notation, which is why their absence is a note rather than a failure.
_MACOS_FONTS = {
    "primary": (
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ),
    "symbol": ("/System/Library/Fonts/Apple Symbols.ttf",),
    "math": (
        "/System/Library/Fonts/Supplemental/STIXTwoMath.otf",
        "/Library/Fonts/STIXTwoMath.otf",
    ),
}
_LINUX_FONTS = {
    "primary": (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/noto/NotoSans-Regular.ttf",
    ),
    "symbol": (
        "/usr/share/fonts/truetype/noto/NotoSansSymbols2-Regular.ttf",
        "/usr/share/fonts/noto/NotoSansSymbols2-Regular.ttf",
    ),
    "math": (
        "/usr/share/fonts/truetype/noto/NotoSansMath-Regular.ttf",
        "/usr/share/fonts/noto/NotoSansMath-Regular.ttf",
    ),
}
# What to tell a user who is missing one. macOS ships all three, so it needs no
# advice; a Linux user gets the package that provides them.
_LINUX_FONT_HINT = " — apt install fonts-dejavu-core or fonts-noto"
_LINUX_MATH_HINT = " — apt install fonts-noto"

# How long to let ``claude plugin list`` run. The CLI is a slow starter, so the
# bound is generous rather than tight; what it rules out is the unbounded wait,
# because a doctor that never returns reports nothing at all.
_PLUGIN_LIST_TIMEOUT = 10.0

# What the plugin list said: lux is there, lux is not there, or the CLI never
# answered. The third is its own outcome — calling it "not installed" would send
# the reader to reinstall a plugin that may be perfectly fine.
_PluginState = Literal["installed", "absent", "unanswered"]


@runtime_checkable
class CheckReporter(Protocol):
    """How a check reports one line: its mark, its message, and whether it counts."""

    def __call__(self, symbol: str, message: str, *, required: bool = True) -> None:
        """Record one check's outcome."""
        ...


@final
class EnvironmentChecks:
    """The machine-level checks ``doctor`` runs, reporting through one reporter."""

    _report: CheckReporter
    _plugin_id: str
    __slots__ = ("_plugin_id", "_report")

    def __new__(cls, report: CheckReporter, plugin_id: str) -> Self:
        """Bind the output reporter and identify the plugin to check."""
        self = super().__new__(cls)
        self._report = report
        self._plugin_id = plugin_id
        return self

    def fonts(self) -> None:
        """Report the display's three fonts, naming the fix for a missing one."""
        known = _MACOS_FONTS if platform.system() == "Darwin" else _LINUX_FONTS
        on_linux = known is _LINUX_FONTS
        self._report_font(
            "Font",
            self._first_existing(known["primary"]),
            missing=f"No Unicode font found{_LINUX_FONT_HINT if on_linux else ''}"
            " (falls back to Latin-only)",
            fatal_when_missing=True,
        )
        self._report_font(
            "Symbol font",
            self._first_existing(known["symbol"]),
            missing="No symbol font found (math symbols may not render)",
            fatal_when_missing=False,
        )
        self._report_font(
            "Math font",
            self._first_existing(known["math"]),
            missing=f"No math font found{_LINUX_MATH_HINT if on_linux else ''}"
            " (Z notation double-struck letters may not render)",
            fatal_when_missing=False,
        )

    def plugin(self) -> None:
        """Report the Claude CLI and whether lux is registered as a plugin."""
        claude = shutil.which("claude")
        if not claude:
            self._report(
                OPTIONAL, "claude CLI not found (needed for plugin)", required=False
            )
            return
        self._report(OK, f"claude CLI: {claude}", required=False)
        self._report_plugin(self._plugin_state(claude))

    def _report_plugin(self, state: _PluginState) -> None:
        """Report the plugin line — one message per outcome, including no answer."""
        if state == "installed":
            self._report(OK, f"Plugin: {self._plugin_id}", required=False)
            return
        if state == "absent":
            self._report(
                OPTIONAL, "Plugin not installed (run 'lux install')", required=False
            )
            return
        self._report(
            OPTIONAL,
            "Plugin state unknown — 'claude plugin list' did not answer within "
            f"{_PLUGIN_LIST_TIMEOUT:.0f}s",
            required=False,
        )

    def wake(self) -> None:
        """Report what a click needs before it can wake an idle Claude Code session.

        The launch flag is printed, not checked: Claude Code drops notices
        without it and tells the sender nothing.
        """
        if proxy := shutil.which("mcp-proxy"):
            self._report(OK, f"mcp-proxy: {proxy}", required=False)
        else:
            self._report(
                OPTIONAL,
                "mcp-proxy not found, so a click cannot wake Claude Code",
                required=False,
            )
        self._report(
            OPTIONAL,
            "A click wakes Claude Code only when it was started with "
            f"--dangerously-load-development-channels=plugin:{self._plugin_id}; "
            "the Hub cannot tell whether it was",
            required=False,
        )
        self._report(
            OPTIONAL,
            "If a click still does nothing, run /mcp there and reconnect "
            "lux and lux-notices",
            required=False,
        )

    def _report_font(
        self, label: str, found: str, *, missing: str, fatal_when_missing: bool
    ) -> None:
        """Report one font as found, or as the note that names what to do about it.

        The primary font's absence reads as a failure and the other two as notes,
        but none of the three is *required*: a box without them still runs lux,
        with less of the alphabet.
        """
        if found:
            self._report(OK, f"{label}: {found}", required=False)
            return
        mark = FAIL if fatal_when_missing else OPTIONAL
        self._report(mark, missing, required=False)

    @staticmethod
    def _first_existing(candidates: tuple[str, ...]) -> str:
        """Return the first existing file, or an empty string if none exists.

        Empty means "no font of this kind here", which every caller renders as its
        own advice — a total answer, so no caller has to unwrap an absence.
        """
        return next((p for p in candidates if Path(p).is_file()), "")

    def _plugin_state(self, claude: str) -> _PluginState:
        """Ask the Claude CLI whether this plugin is installed, under a time bound.

        The run is bounded because doctor is what a user reaches for when
        something is already wrong, and a diagnostic that hangs on one check
        reports none of the others either. A run that does not come back is
        answered as such rather than as an absent plugin.
        """
        try:
            listed = subprocess.run(  # noqa: S603  # resolved binary, fixed argv
                [claude, "plugin", "list"],
                capture_output=True,
                text=True,
                check=False,
                stdin=subprocess.DEVNULL,
                timeout=_PLUGIN_LIST_TIMEOUT,
            )
        except subprocess.TimeoutExpired:
            return "unanswered"
        return "installed" if self._plugin_id in listed.stdout else "absent"
