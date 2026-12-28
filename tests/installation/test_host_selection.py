"""Which hosts ``lux install`` and ``lux uninstall`` act on."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from punt_lux.cli.__main__ import app


@pytest.fixture
def bare(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A HOME and a PATH with no hosts."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", str(tmp_path / "stubs"))
    for name in ("LUX_PLUGINS", "LUX_NO_PLUGIN"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / "stubs").mkdir()
    return tmp_path


def _stub(home: Path, name: str) -> None:
    path = home / "stubs" / name
    path.write_text("#!/bin/sh\nexit 1\n")
    path.chmod(0o755)


@pytest.mark.parametrize(
    ("args", "env", "said", "code"),
    [
        (["--dry-run"], {}, "Dry run: plugins: claude,pi", 0),
        (["--dry-run", "--plugins", "pi"], {}, "Dry run: plugins: pi", 0),
        (["--dry-run"], {"LUX_PLUGINS": "devin"}, "Dry run: plugins: devin", 0),
        (["--dry-run"], {"LUX_NO_PLUGIN": "1"}, "Dry run: plugins: none", 0),
        (["--no-plugin"], {}, "plugins: none", 0),
        (["--plugins", "pi,pi"], {}, "Expected unique hosts", 1),
        (["--plugins", "vim"], {}, "Expected unique hosts", 1),
        (["--no-plugin", "--plugins", "pi"], {}, "Conflicting plugin", 1),
        ([], {"LUX_NO_PLUGIN": "yes"}, "Set LUX_NO_PLUGIN to 0 or 1", 1),
        (["--plugins", "devin"], {}, "Devin unavailable", 1),
    ],
)
def test_the_selected_hosts(
    bare: Path,
    monkeypatch: pytest.MonkeyPatch,
    args: list[str],
    env: dict[str, str],
    said: str,
    code: int,
) -> None:
    _stub(bare, "claude")
    _stub(bare, "pi")
    for name, value in env.items():
        monkeypatch.setenv(name, value)

    result = CliRunner().invoke(app, ["install", "--non-interactive", *args])

    assert result.exit_code == code, result.output
    assert said in result.output


def test_a_signed_out_devin_is_skipped_when_it_was_only_detected(bare: Path) -> None:
    _stub(bare, "devin")

    result = CliRunner().invoke(app, ["install", "--non-interactive"])

    assert result.exit_code == 0, result.output
    assert "Devin unavailable" in result.output
    assert "plugins: none" in result.output


@pytest.mark.parametrize("host", ["claude", "pi"])
def test_a_receipt_is_kept_when_its_host_is_gone(bare: Path, host: str) -> None:
    receipts = bare / ".local/share/punt-labs/lux/registrations"
    receipts.mkdir(parents=True)
    (receipts / host).write_text("kept")

    result = CliRunner().invoke(app, ["uninstall"])

    assert result.exit_code == 0, result.output
    assert f"Kept {host} receipt" in result.output
    assert (receipts / host).read_text() == "kept"
