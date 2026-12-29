"""macOS launchd backend for daemon lifecycle."""

from __future__ import annotations

import logging
import subprocess
import textwrap
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Self, final
from xml.sax.saxutils import escape as _xml_escape

from punt_service._backends import ServiceBackend
from punt_service._launchctl import launchctl
from punt_service._launchd_install import LaunchdInstallation
from punt_service._launchd_plist import LaunchdPlist
from punt_service._launchd_restart import LaunchdRestart

if TYPE_CHECKING:
    from punt_service.service_spec import ServiceSpec

logger = logging.getLogger(__name__)

__all__ = ["LaunchdBackend"]


@final
class LaunchdBackend(ServiceBackend):  # pylint: disable=too-few-public-methods
    """Implement ServiceBackend for launchd (plist)."""

    __slots__ = ("_plist",)

    _plist: LaunchdPlist
    STATUS_TIMEOUT_SECONDS: ClassVar[float] = 2.0

    def __new__(cls, spec: ServiceSpec) -> Self:
        self = super().__new__(cls)
        self._plist = LaunchdPlist(spec)
        return self

    def config_path(self) -> Path:
        """Return the plist path."""
        return self._plist.path

    def is_active(self) -> bool:
        """Return whether the daemon launchd service is loaded."""
        result = subprocess.run(
            ["launchctl", "list", self._plist.spec.launchd_label],
            capture_output=True,
            text=True,
        )
        return result.returncode == 0

    def registration_status(self) -> str:
        """Return a bounded launchd registration status without retaining output."""
        status = subprocess.run(
            ["launchctl", "print", self._plist.target],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=LaunchdBackend.STATUS_TIMEOUT_SECONDS,
        ).returncode
        return f"launchctl print {self._plist.target}: rc={status}"

    def install(self) -> bool:
        """Write the plist and bootstrap the service into launchd.

        Return true if the service is already active with the intended plist.
        Leave an unchanged service running: an MCP session can prevent the
        daemon from exiting promptly. A changed plist requires a verified stop
        before the new version can load.
        """
        return LaunchdInstallation(self._plist, self._bootstrap).run(
            self._plist_content(), active=self.is_active()
        )

    def enable_autostart(self) -> bool:
        return launchctl.run(["launchctl", "enable", self._plist.target], verb="enable")

    def uninstall(self) -> None:
        """Remove the plist, then boot the job out of launchd (if loaded).

        The plist goes first so that nothing can load the job from it again while
        the job is being unloaded.
        """
        if not self._plist.path.exists() and not self.is_active():
            logger.info("No plist at %s; nothing to uninstall", self._plist.path)
            return
        self._plist.path.unlink(missing_ok=True)
        logger.info("Removed %s", self._plist.path)
        target = self._plist.target
        launchctl.run(["launchctl", "bootout", target], verb="bootout")

    def stop(self) -> bool:
        """Boot out registration (plist stays); missing config is a no-op.

        KeepAlive respawns plain SIGTERM; deregistration is the actual stop.
        """
        if not self._plist.path.exists():
            logger.info("No plist found at %s -- nothing to stop", self._plist.path)
            return True
        target = self._plist.target
        return launchctl.run(["launchctl", "bootout", target], verb="bootout")

    def restart(self) -> bool:
        """Kickstart a loaded job, or bootstrap its missing registration."""
        result = subprocess.run(
            ["launchctl", "kickstart", "-k", self._plist.target],
            capture_output=True,
            text=True,
            check=False,
        )
        return LaunchdRestart(self._plist, self._bootstrap).finish(result)

    def start(self) -> bool:
        """Kickstart registration without -k, else bootstrap installed config.

        Clean Display exit retains its job; repeated bootstrap fails with rc=5.
        A plain kickstart leaves any already-running job alone.
        """
        if self.is_active():  # this backend's existing contract means loaded
            target = self._plist.target
            return launchctl.run(["launchctl", "kickstart", target], verb="kickstart")
        return self._bootstrap()

    def _bootstrap(self) -> bool:
        return launchctl.run(
            ["launchctl", "bootstrap", launchctl.gui_domain(), str(self._plist.path)],
            verb="bootstrap",
        )

    def _plist_content(self) -> str:
        """Generate the launchd plist XML for the service."""
        exec_args = self._plist.spec.resolve_exec_args()
        program_args = "\n".join(
            f"        <string>{_xml_escape(a)}</string>" for a in exec_args
        )
        return textwrap.dedent(f"""\
            <?xml version="1.0" encoding="UTF-8"?>
            <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
              "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
            <plist version="1.0">
            <dict>
                <key>Label</key>
                <string>{self._plist.spec.launchd_label}</string>{self._program()}
                <key>ProgramArguments</key>
                <array>
            {program_args}
                </array>
                <key>RunAtLoad</key>
                <true/>
            {self._keep_alive_block()}
            </dict>
            </plist>
        """).lstrip()

    def _program(self) -> str:
        """Return the ``Program`` entry on lines of its own, or nothing."""
        launcher = self._plist.spec.launcher
        if launcher is None:
            return ""
        indent = "\n" + " " * 16
        path = _xml_escape(str(launcher))
        return f"{indent}<key>Program</key>{indent}<string>{path}</string>"

    def _keep_alive_block(self) -> str:
        """Return the ``KeepAlive`` stanza: bare, or crash-only per the spec.

        Bare ``<true/>`` respawns on any exit, including a clean one — right
        for the always-on Hub, wrong for the demand-driven display, whose own
        clean exit is operator-initiated (design §4) and must not respawn.
        """
        crash_only = (
            "    <key>KeepAlive</key>\n"
            "    <dict>\n"
            "        <key>SuccessfulExit</key>\n"
            "        <false/>\n"
            "    </dict>"
        )
        always = "    <key>KeepAlive</key>\n    <true/>"
        return crash_only if self._plist.spec.restart_on_crash_only else always
