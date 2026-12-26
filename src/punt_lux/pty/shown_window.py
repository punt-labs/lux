"""What the Hub holds of one terminal's window."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ShownWindow:
    """A window's title, and whether the Hub holds it out of replication."""

    title: str
    is_quarantined: bool = False

    def keeps(self, label: str) -> bool:
        """Say whether the window is left as it is for a session named ``label``.

        Publishing a quarantined window again would end the quarantine.
        """
        return self.is_quarantined or self.title == label
