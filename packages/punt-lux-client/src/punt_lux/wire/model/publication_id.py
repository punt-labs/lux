"""Recognize the Hub-only namespace; client keys always contain a separator."""

from __future__ import annotations

import re


def is_publication(frame_id: str) -> bool:
    """Identify a passive frame by its complete unscoped lifetime ID."""
    return re.fullmatch(r"report-[a-f0-9]{32}", frame_id) is not None
