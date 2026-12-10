"""Structured output types for the Lux CLI."""

from __future__ import annotations

from typing import TypedDict


class EnablementReport(TypedDict):
    """Repository activation state and any lines to tell the user.

    ``notice`` holds the permission rules removed and the guide-refresh result,
    one per line, or ``None`` when there is nothing to report.
    """

    enabled: bool
    deciding_file: str
    notice: str | None
