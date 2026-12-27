"""Machine-local opt-in supervisor registration, independent of Display demand."""

from __future__ import annotations

from typing import ClassVar, Self

from punt_lux.service.terminal_enablement import TerminalEnablement
from punt_lux.service.terminal_removal import TerminalRemoval
from punt_lux.service.terminal_restart import TerminalRestart
from punt_service import NoPidRecord, ServiceManager, ServiceSpec


class TerminalService(ServiceManager):
    __slots__ = ()
    _SPEC: ClassVar[ServiceSpec] = ServiceSpec(
        display_name="luxd-pty",
        launchd_label="com.punt-labs.luxd-pty",
        systemd_unit="luxd-pty",
        systemd_description="Lux terminal owner and menu launcher",
        binary_name="luxd-pty",
        extra_args=(),
        cli_verb="terminal",
        process_name="luxd-pty",
        cli_name="lux",
        log_path="~/.punt-labs/lux/logs/lux.log",
    )

    def __new__(cls) -> Self:
        """Supervise luxd-pty, which has no fixed port and so no pid record."""
        return super().__new__(cls, record=NoPidRecord())

    def enable(self) -> str:
        """Install and start only on the machine whose operator enables it."""
        return TerminalEnablement(self, self._backend).enable()

    def restart(self, *, end_programs: bool = False) -> str:
        """Take the installed build, keeping the programs where the daemon can."""
        restart = TerminalRestart(super().restart, lambda: self.is_active)
        return restart.run(end_programs=end_programs)

    def uninstall(self) -> str:
        """Remove the registration and say what that ended."""
        removal = TerminalRemoval(super().uninstall, lambda: self.is_active)
        return removal.run()

    def disable(self) -> str:
        """Explicit disable stops held programs and removes supervisor registration."""
        return self.uninstall()
