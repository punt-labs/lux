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
        ("exit 3", "status 3"),
        ("echo boom >&2; exit 1", "boom"),
    ],
    ids=["died-silently", "died-saying-why"],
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


def test_a_census_that_hangs_blames_the_service_not_the_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.executable", _interpreter(tmp_path, "exec sleep 30"))
    monkeypatch.setattr(TerminalReport, "TIMEOUT_S", 1.0)

    said = TerminalReport(tmp_path / "socket").sentence()

    assert said == (
        "the terminal service did not answer within 1 seconds, "
        "so how many terminals it holds is not known"
    )


def test_the_census_does_not_import_a_package_from_the_working_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shadow = tmp_path / "punt_lux" / "pty"
    shadow.mkdir(parents=True)
    (shadow.parent / "__init__.py").write_text("")
    (shadow / "__init__.py").write_text("")
    (shadow / "census_entry.py").write_text("print('CWD_SHADOW_CENSUS')\n")
    monkeypatch.delenv("PYTHONPATH", raising=False)
    monkeypatch.delenv("PYTHONSAFEPATH", raising=False)
    monkeypatch.chdir(tmp_path)

    said = TerminalReport(tmp_path / "socket").sentence()

    assert "CWD_SHADOW_CENSUS" not in said
