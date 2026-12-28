"""Give this machine the mcp-proxy a click needs to wake Claude Code.

mcp-proxy is shared with other tools, so one that is already installed is only
ever read, and removing Lux leaves it where it is.
"""

from __future__ import annotations

import shutil
import sys
from subprocess import TimeoutExpired
from typing import ClassVar, final

from punt_lux.installation.program import Program
from punt_lux.installation.proxy_release import ProxyRelease
from punt_lux.installation.proxy_state import ProxyState
from punt_lux.installation.proxy_version import ProxyVersion
from punt_lux.installation.wake_off import WakeOffError

__all__ = ["McpProxy"]


@final
class McpProxy:
    """Add a missing mcp-proxy with Homebrew or the pinned download."""

    _formula: ClassVar[str] = "punt-labs/tap/mcp-proxy"
    __slots__ = ()

    def ensure(self) -> str:
        """Return the line to tell the user, empty when nothing changed.

        Failure is reported in that line and never raised: Lux works without
        mcp-proxy, only without waking Claude Code.
        """
        state = ProxyState.read()
        if not state.absent:
            return state.complaint
        brew = shutil.which("brew")
        # Said first, on stderr: either step can take minutes, and the installer
        # script holds back stdout until it is done.
        sys.stderr.write("Installing mcp-proxy, so a click can wake Claude Code...\n")
        sys.stderr.flush()
        try:
            return self._brewed(brew) if brew else self._downloaded()
        except WakeOffError as off:
            return str(off)

    def _brewed(self, brew: str) -> str:
        failed = "Homebrew could not install mcp-proxy"
        run = f"Run `brew install {self._formula}`."
        try:
            result = Program(brew).run(
                ("install", self._formula), 300, {"HOMEBREW_NO_INSTALL_UPGRADE": "1"}
            )
        except TimeoutExpired:
            slow = "Homebrew took too long to install mcp-proxy"
            raise WakeOffError(slow, run) from None
        except OSError as error:
            raise WakeOffError(
                f"Homebrew could not be run{WakeOffError.system_words(error)}",
                "Repair Homebrew, then run `lux install`.",
            ) from None
        except ValueError:
            raise WakeOffError(failed, run) from None
        if result.returncode:
            raise WakeOffError(failed, run)
        if shutil.which("mcp-proxy") is None:
            raise WakeOffError(
                "Homebrew has installed mcp-proxy but it is not on PATH",
                "Run `brew link mcp-proxy`.",
            )
        state = ProxyState.read(seconds=60)
        return state.complaint or f"Installed mcp-proxy at {state.path}."

    def _downloaded(self) -> str:
        target = ProxyState.target()
        ProxyRelease().publish(target)
        installed = f"Installed mcp-proxy {ProxyVersion.number} at {target}."
        return ProxyState.read(seconds=60).complaint or installed
