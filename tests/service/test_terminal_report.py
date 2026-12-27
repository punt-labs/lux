"""A census that cannot be had is said, never raised."""

from __future__ import annotations

from pathlib import Path

import pytest

from punt_lux.service.terminal_report import TerminalReport

_PREFIX = "how many terminals it holds is not known (this install cannot read them: "


def _interpreter(tmp_path: Path, body: str) -> str:
    """An executable standing in for Python, which runs ``body`` instead."""
    script = tmp_path / "interpreter"
    script.write_text(f"#!/bin/sh\n{body}\n")
    script.chmod(0o700)
    return str(script)


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ("exec sleep 30", "no answer within 1 s"),
        ("exit 3", "status 3"),
        ("echo boom >&2; exit 1", "boom"),
    ],
    ids=["hung", "died-silently", "died-saying-why"],
)
def test_it_says_why_there_is_no_census(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str, reason: str
) -> None:
    monkeypatch.setattr("sys.executable", _interpreter(tmp_path, body))
    monkeypatch.setattr(TerminalReport, "TIMEOUT_S", 1.0)

    said = TerminalReport(tmp_path / "socket").sentence()

    assert said == f"{_PREFIX}{reason})"


def test_a_census_that_cannot_be_started_is_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.executable", str(tmp_path / "gone"))

    said = TerminalReport(tmp_path / "socket").sentence()

    assert said.startswith(_PREFIX)
    assert "No such file" in said
