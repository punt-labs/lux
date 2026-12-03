"""The ratchet audit logs are JSON Lines: a merge conflict marker corrupts them."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

_RATCHET_DIR = Path(__file__).resolve().parent.parent / ".punt-labs" / "oo-ratchet"
_LOGS = sorted(_RATCHET_DIR.glob("*.jsonl"))


def test_the_ratchet_directory_holds_audit_logs() -> None:
    assert _LOGS


@pytest.mark.parametrize("log", _LOGS, ids=lambda p: p.name)
def test_every_line_of_an_audit_log_is_json(log: Path) -> None:
    bad = [
        number
        for number, line in enumerate(log.read_text().splitlines(), start=1)
        if line.strip() and not _parses(line)
    ]

    assert not bad, f"{log.name}: lines that are not JSON: {bad}"


def _parses(line: str) -> bool:
    try:
        json.loads(line)
    except json.JSONDecodeError:
        return False
    return True
