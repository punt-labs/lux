"""The launcher operations' result models."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Self

from pydantic import BaseModel, ConfigDict

from punt_lux.wire.stream.launcher_requests import LauncherListing

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.operations.addressed_host import AddressedHost

__all__ = ["LauncherAdded", "LauncherEntry", "LauncherList"]


class LauncherAdded(BaseModel):
    """A launcher was added; ``table`` keeps it when pasted into the file."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["ok"] = "ok"
    name: str
    table: str


class LauncherEntry(BaseModel):
    """One listed launcher, and whether it was added at runtime."""

    model_config = ConfigDict(frozen=True)

    name: str
    added: bool
    folder: str = ""
    project: str = ""

    def line(self) -> str:
        """Show where to find this program when several share its name."""
        if self.project:
            return f"{self.name}  (project: {self.project})"
        if self.folder:
            return f"{self.name}  (folder: {self.folder})"
        return f"{self.name}  (added)" if self.added else self.name


class LauncherList(BaseModel):
    """One machine's launchers, their file and what is wrong with it."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["ok"] = "ok"
    launchers: list[LauncherEntry]  # the file's, then the added ones
    path: str
    problem_count: int
    problems: list[str]  # as many of the problems as the reply had room for
    elsewhere_count: int = 0  # file entries that ``hosts`` leaves out here
    machine: str = ""  # who lists them; given when entries are left out

    @classmethod
    def from_reply(cls, reply: Mapping[str, object]) -> Self:
        """Read the daemon's listing.

        Raises:
            ControlError: The reply is not a usable listing.
        """
        listing = LauncherListing.from_result(reply)
        first_added = len(listing.names) - listing.added_count
        return cls(
            launchers=[
                LauncherEntry(
                    name=name,
                    added=index >= first_added,
                    folder=listing.folder(index),
                    project=listing.project(index),
                )
                for index, name in enumerate(listing.names)
            ],
            path=listing.path,
            problem_count=listing.problem_count,
            problems=list(listing.problems),
            elsewhere_count=listing.elsewhere_count,
            machine=listing.host,
        )

    def lines(self, host: AddressedHost) -> list[str]:
        """Return the list as a person reads it."""
        return [
            *self._name_lines(),
            *self._elsewhere_lines(),
            f"file: {host.on(self.path)}",
            *self._problem_lines(),
        ]

    def _name_lines(self) -> list[str]:
        return [entry.line() for entry in self.launchers] or ["no launchers"]

    def _elsewhere_lines(self) -> list[str]:
        if not self.elsewhere_count:
            return []
        noun = "launcher is" if self.elsewhere_count == 1 else "launchers are"
        counted = f"{self.elsewhere_count} {noun} for other hosts"
        return [f"{counted}; this machine is {self.machine}"]

    def _problem_lines(self) -> list[str]:
        if not self.problem_count:
            return []
        noun = "problem" if self.problem_count == 1 else "problems"
        lines = [f"{self.problem_count} {noun} in the file:"]
        lines.extend(f"  {problem}" for problem in self.problems)
        if more := self.problem_count - len(self.problems):
            lines.append(f"  and {more} more")
        return lines
