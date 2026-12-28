"""Run read-only host diagnostics independently of the Claude integration."""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from urllib.parse import quote

from punt_lux.kernel.checkout import ActivationState, Checkout
from punt_lux.service.doctor_checks import CheckReporter
from punt_lux.service.doctor_report import FAIL, OK, OPTIONAL

__all__ = ["OpenCodeDoctor"]

# A host the installer has just started took 34 s to load Lux and connect to it.
_STARTUP_SECONDS = 60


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
        self._report_checkout()
        try:
            self._probe(node, host)
        except (OSError, subprocess.SubprocessError, ValueError):
            self.check(FAIL, "OpenCode unavailable. Check opencode plugin list.")

    def _report_checkout(self) -> None:
        checkout = Checkout.find(Path.cwd())
        match checkout and checkout.reported_state():
            case ActivationState(enabled=True):
                self.check(OK, "Checkout enabled")
            case ActivationState(unreadable=True) as state:
                self.check(FAIL, state.describe())
            case _:
                self.check(OPTIONAL, "Checkout disabled. Opt in with /lux/enable.")

    @staticmethod
    def _run(binary: str, args: list[str], payload: str = "") -> str:
        if not Path(binary).is_absolute():
            raise ValueError("Expected an absolute executable path")
        result = subprocess.run(  # noqa: S603
            [binary, *args],
            capture_output=True,
            text=True,
            timeout=18,
            input=payload,
            check=True,
        )
        return result.stdout.strip()

    def _registry(self, host: str, operation: str) -> str:
        header = "x-opencode-directory:" + quote(str(Path.cwd()), safe="")
        deadline = time.monotonic() + _STARTUP_SECONDS
        while True:
            raw = self._run(host, ["api", operation, "-H", header])
            if operation not in ("plugin.list", "mcp.list"):
                return raw
            if self._ready(raw) or time.monotonic() >= deadline:
                return raw
            time.sleep(0.2)

    @staticmethod
    def _ready(raw: str) -> bool:
        response = json.loads(raw)
        if isinstance(response, list):
            return True
        for row in response.get("data", []):
            if row.get("id", row.get("name")) == "lux":
                status = row.get("state", row.get("status", {}))
                return status.get("status") in {
                    "active",
                    "connected",
                    "failed",
                    "disabled",
                }
        return False

    def _probe(self, node: str, host: str) -> None:
        script = Path(__file__).with_name("opencode_probe.mjs")
        operations = (
            "config.get",
            "plugin.list",
            "skill.list",
            "command.list",
            "mcp.list",
        )
        data = {name: self._registry(host, name) for name in operations}
        data["version"] = self._run(host, ["--version"])
        output = self._run(node, [str(script), version("punt-lux")], json.dumps(data))
        if not output:
            raise ValueError("No OpenCode diagnostics")
        for line in output.splitlines():
            mark, _, message = line.partition(" ")
            self.check({"ok": OK, "fail": FAIL, "info": OPTIONAL}[mark], message)
