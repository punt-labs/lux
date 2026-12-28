"""Which hosts one install or removal acts on."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Self

from punt_lux.installation.host import Host

__all__ = ["HostSelection"]


@dataclass(frozen=True, slots=True)
class HostSelection:
    """What the user asked for, resolved against the hosts this machine has."""

    selection: str
    removing: bool
    automatic: bool
    hosts: ClassVar[tuple[str, ...]] = ("claude", "pi", "opencode", "devin")

    @classmethod
    def requested(
        cls, plugins: str | None, *, removing: bool, no_plugin: bool = False
    ) -> Self:
        """Resolve host defaults once before probing the environment.

        ``plugins`` is None when the option was not given, which is how a
        default differs from an empty list.
        """
        if cls._refused(no_plugin=no_plugin):
            if plugins not in (None, "none"):
                raise ValueError("Conflicting plugin selections")
            return cls("none", removing, automatic=False)
        selection = plugins if plugins is not None else os.getenv("LUX_PLUGINS")
        return cls(selection or "", removing, selection is None)

    @staticmethod
    def _refused(*, no_plugin: bool) -> bool:
        legacy = os.getenv("LUX_NO_PLUGIN", "0")
        if legacy not in ("0", "1"):
            raise ValueError("Set LUX_NO_PLUGIN to 0 or 1")
        return no_plugin or legacy == "1"

    def names(self, receipts: Path) -> list[str]:
        """Return the hosts asked for, or detected; *receipts* records installs."""
        if self.selection == "none":
            return []
        if not self.automatic:
            return self._explicit()
        if self.removing:
            return [name for name in self.hosts if (receipts / name).is_file()]
        return [name for name in self.hosts if shutil.which(name)]

    def _explicit(self) -> list[str]:
        names = self.selection.split(",")
        if len(set(names)) != len(names) or not set(names).issubset(self.hosts):
            raise ValueError("Expected unique hosts: claude,pi,opencode,devin or none")
        return names

    def narrow(self, names: list[str]) -> str:
        """Drop from *names* the hosts that cannot be changed now, and say why."""
        notice = self._signed_out(names)
        if self.removing and self.automatic:
            notice += self._missing(names)
        return notice

    def _signed_out(self, names: list[str]) -> str:
        if "devin" not in names:
            return ""
        executable = shutil.which("devin")
        if executable and Host("devin", str(Path(executable).absolute())).signed_in():
            return ""
        message = "Devin unavailable. Run devin auth login and retry."
        if not self.automatic:
            raise RuntimeError(message)
        names.remove("devin")
        return message + "\n"

    @staticmethod
    def _missing(names: list[str]) -> str:
        """Keep the receipt of a host whose program is gone, for a later removal."""
        gone = [n for n in ("pi", "claude") if n in names and not shutil.which(n)]
        for name in gone:
            names.remove(name)
        return "".join(f"Kept {n} receipt. Restore its CLI and retry.\n" for n in gone)
