"""Discover and change Lux registrations through each host's native interface."""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from typing import cast

from punt_lux.installation.bundle import Bundle

__all__ = ["Host"]


@dataclass(frozen=True, slots=True)
class Host:
    """One locally installed host. Inventory is never copied to diagnostic output."""

    name: str
    executable: str

    def run(self, *args: str) -> str:
        """Run a bounded user-scope command outside all projects."""
        result = subprocess.run(  # noqa: S603
            [self.executable, *args],
            cwd=Path.home(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
            env={**os.environ, "NO_COLOR": "1", "GIT_TERMINAL_PROMPT": "0"},
        )
        if result.returncode:
            raise RuntimeError(
                f"{self.name} {args[0]} failed. Check login and plugin permissions."
            )
        return result.stdout

    def inventory(self, target: str) -> bool:
        """Return whether the expected registration exists; refuse ambiguous owners."""
        if self.name == "opencode":
            return self._native(target)
        if self.name == "claude":
            return self._claude()
        if self.name == "pi":
            listing = self.run("list", "--no-approve").split("Project packages:")[0]
            if "@punt-labs/lux-pi" in listing:
                raise RuntimeError("Pi: preserve manual Lux package")
            return target in {line.strip() for line in listing.splitlines()}
        return self._devin(target)

    def _claude(self) -> bool:
        return bool(self._claude_entry())

    def _claude_entry(self) -> dict[str, object]:
        items: list[dict[str, object]] = json.loads(
            self.run("plugin", "list", "--json")
        )
        for item in items:
            if item.get("id") == "lux@punt-labs" and item.get("scope") == "user":
                return item
        return {}

    @staticmethod
    def _compatible(installed: object) -> bool:
        # The Claude package is published separately. These two releases use
        # the same direct HTTP MCP tools and checkout markers.
        release = version("punt-lux")
        return installed == release or (release == "0.38.0" and installed == "0.37.0")

    def _require_release(self) -> None:
        """Refuse an unpinned marketplace update before changing Claude's plugin."""
        markets = json.loads(self.run("plugin", "marketplace", "list", "--json"))
        for market in markets:
            if market.get("name") != "punt-labs":
                continue
            path = Path(market["installLocation"]) / ".claude-plugin/marketplace.json"
            catalog = json.loads(path.read_bytes())
            for item in catalog["plugins"]:
                if item.get("name") == "lux" and self._compatible(item.get("version")):
                    return
        raise RuntimeError(
            "Claude: matching Lux release unavailable; kept installed version"
        )

    def _check_claude(self, *, upgrade: bool) -> None:
        entry = self._claude_entry()
        if entry.get("enabled") is not True:
            raise RuntimeError("Claude: enable lux@punt-labs before retrying")
        if self._compatible(entry.get("version")):
            return
        if upgrade:
            self.run("plugin", "marketplace", "update", "punt-labs")
            self._require_release()
            self.run("plugin", "update", "lux@punt-labs", "--scope", "user")
            self._check_claude(upgrade=False)
            return
        raise RuntimeError(
            "Claude: check the version with claude plugin update lux@punt-labs"
        )

    def _devin(self, target: str) -> bool:
        listing = self.run("plugins", "list")
        if re.search(r"(?m)^\s*(?:•\s*)?lux\s", listing) and target not in listing:
            raise RuntimeError("Devin: cannot verify the existing Lux plugin source")
        return target in listing

    def signed_in(self) -> bool:
        """Check Devin authentication without displaying account information."""
        try:
            return bool(re.search(r"(?im)^logged in\b", self.run("auth", "status")))
        except RuntimeError:
            return False

    @staticmethod
    def _manual(item: object, directory: Path) -> bool:
        if isinstance(item, list) and item:
            item = cast("list[object]", item)[0]
        if not isinstance(item, str):
            return False
        if "@punt-labs/lux-opencode" in item:
            return True
        package = directory / item / "package.json"
        if not package.is_file():
            return False
        return bool(
            json.loads(package.read_bytes()).get("name") == "@punt-labs/lux-opencode"
        )

    def _conflicts(self) -> None:
        sources = json.loads(self.run("debug", "config", "--standalone"))
        for source in sources:
            config = source.get("info", {})
            mcp = config.get("mcp", {})
            if "lux" in mcp.get("servers", mcp):
                raise RuntimeError("OpenCode: manual Lux MCP entry conflicts with Lux")
            for item in config.get("plugins", []):
                if self._manual(item, Path(source["path"]).parent):
                    raise RuntimeError("OpenCode: preserve manual Lux registration")

    def _native(self, target: str) -> bool:
        package = Bundle(self.name)
        links = package.links()
        if self.executable:
            self._conflicts()
        present = False
        for link in links:
            if link.is_symlink() and str(link.readlink()) == target:
                present = True
            elif not package.named(link):
                raise RuntimeError(
                    f"OpenCode: preserve an unmanaged plugin at {link.name}"
                )
        return present

    def _retire(self) -> None:
        """Unlink every release, including one an older installer left behind."""
        for link in Bundle(self.name).links():
            link.unlink()

    def add(self, target: str) -> None:
        """Activate a staged release or the official Claude marketplace entry."""
        if self.name == "opencode":
            self._retire()
            link = Bundle(self.name).link(target)
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(target, target_is_directory=True)
        elif self.name == "pi":
            self.run("install", target, "--no-approve")
        elif self.name == "devin":
            self.run("plugins", "install", target, "--local", "--yes")
        else:
            self.run("plugin", "install", target, "--scope", "user")

    def prepare_marketplace(self) -> bool:
        """Return whether this installation added the Claude marketplace."""
        if self.name != "claude":
            return False
        markets = json.loads(self.run("plugin", "marketplace", "list", "--json"))
        if not any(m.get("name") == "punt-labs" for m in markets):
            self.run(
                "plugin",
                "marketplace",
                "add",
                "https://github.com/punt-labs/claude-plugins.git",
            )
            return True
        return False

    def undo_marketplace(self) -> None:
        """Keep a new marketplace if another plugin has started using it."""
        entries = json.loads(self.run("plugin", "list", "--json"))
        if not any(item.get("id", "").endswith("@punt-labs") for item in entries):
            self.run("plugin", "marketplace", "remove", "punt-labs")

    def remove(self, target: str) -> None:
        """Remove only an owned, still matching user-scope registration."""
        if not self.inventory(target):
            return
        if self.name == "opencode":
            self._retire()
        elif self.name == "pi":
            self.run("remove", target, "--no-approve")
        elif self.name == "devin":
            self.run("plugins", "remove", "lux", "--local")
        else:
            self.run("plugin", "uninstall", target, "--scope", "user", "--keep-data")

    def verify(self, target: str, *, upgrade: bool = False) -> None:
        """Require native discovery after registration."""
        if not self.inventory(target):
            raise RuntimeError(f"{self.name} did not register Lux")
        if self.name == "claude":
            self._check_claude(upgrade=upgrade)
        if self.name == "opencode":
            listing = self.run("plugin", "list", "--standalone")
            if not any(str(link) in listing for link in Bundle(self.name).links()):
                raise RuntimeError("OpenCode did not discover the Lux plugin")
