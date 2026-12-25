"""Closed session-state vocabulary for the daemon's authoritative parser."""

from __future__ import annotations

from enum import StrEnum


class SessionState(StrEnum):
    RUNNING = "running"
    EXITED = "exited"
    HELD = "held"  # ended, its screen kept until the user closes it
    FAILED = "failed"
    CLOSED = "closed"
