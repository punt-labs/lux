"""Run read-only host diagnostics independently of the Claude integration."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

from punt_lux.service.doctor_checks import CheckReporter
from punt_lux.service.doctor_report import FAIL, OK, OPTIONAL
from punt_lux.service.repo_activation import Checkout

__all__ = ["OpenCodeDoctor"]


@dataclass(frozen=True, slots=True)
class OpenCodeDoctor:
    """Check the actual OpenCode registry for the invoking checkout."""

    check: CheckReporter

    def report(self) -> None:
        """Fail closed when the host, probe, or inventory is unavailable."""
        host = shutil.which("opencode")
        node = shutil.which("node")
        if not host:
            self.check(FAIL, "OpenCode CLI missing. Install OpenCode 2.6.4.")
            return
        if not node:
            self.check(FAIL, "OpenCode needs Node 22.23 or newer.")
            return
        if Checkout.enabled_at(Path.cwd()) is None:
            self.check(OPTIONAL, "Checkout disabled. Opt in with /lux/enable.")
        else:
            self.check(OK, "Checkout enabled")
        try:
            self._probe(node, host)
        except (OSError, subprocess.TimeoutExpired):
            self.check(FAIL, "OpenCode unavailable. Check opencode plugin list.")

    def _probe(self, node: str, host: str) -> None:
        script = Path(__file__).with_name("opencode_probe.mjs")
        result = subprocess.run(  # noqa: S603
            [node, str(script), host, version("punt-lux")],
            capture_output=True,
            text=True,
            timeout=65,
            stdin=subprocess.DEVNULL,
            check=False,
        )
        if result.returncode or not result.stdout.strip():
            self.check(FAIL, "OpenCode probe failed. Check Node and opencode api.")
            return
        for line in result.stdout.splitlines():
            mark, _, message = line.partition(" ")
            self.check({"ok": OK, "fail": FAIL, "info": OPTIONAL}[mark], message)
