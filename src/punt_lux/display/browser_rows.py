"""Immutable Display snapshots for the Hub connections browser."""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["BrowserHub", "BrowserItem", "BrowserRoom"]


@dataclass(frozen=True, slots=True)
class BrowserItem:
    """One frame or client and the public detail shown below its title."""

    key: str
    title: str
    detail: str

    def description(self) -> str:
        """Format the two visible lines for the clipboard."""
        return f"{self.title}: {self.detail}" if self.detail else self.title


@dataclass(frozen=True, slots=True)
class BrowserRoom:
    """A numbered room or the unnumbered group of unplaced entries."""

    key: str
    number: int | None
    name: str
    frames: int
    items: tuple[BrowserItem, ...]

    @property
    def number_text(self) -> str:
        """Leave the number column blank for the None group."""
        return "" if self.number is None else str(self.number)

    def details(self, label: str) -> str:
        """Copy only the displayed names and descriptions, one entry per line."""
        lines = [f"{label} / {self.name}"]
        lines.extend(item.description() for item in self.items)
        return "\n".join(
            "".join(c if c.isprintable() else " " for c in s) for s in lines
        )


@dataclass(frozen=True, slots=True)
class BrowserHub:
    """A connected Hub, with its reported totals and current rooms."""

    key: str
    label: str
    transport: str
    clients: int | None
    frames: int
    rooms: tuple[BrowserRoom, ...]

    def summary(self) -> str:
        """Distinguish a missing client count from a reported zero."""
        clients = "Client count unavailable"
        if self.clients is not None:
            clients = f"{self.clients} client" + ("" if self.clients == 1 else "s")
        frames = f"{self.frames} frame" + ("" if self.frames == 1 else "s")
        return "  ·  ".join((self.label, self.transport, clients, frames))
