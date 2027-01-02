"""Read-only Pi diagnostics distinguish an old skill from an installed extension."""

from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch
from zipfile import ZipFile

from typer.testing import CliRunner

from punt_lux.cli.__main__ import app
from punt_lux.installation.bundle import Bundle
from punt_lux.installation.host import Host
from punt_lux.installation.host_selection import HostSelection
from punt_lux.installation.transaction import Transaction

if TYPE_CHECKING:
    import pytest


def _doctor(ok: bool) -> str:
    result = CliRunner().invoke(app, ["doctor", "--host", "pi", "--json"])
    assert result.exit_code == int(not ok), result.output
    assert "private-inventory" not in result.output
    return str(json.loads(result.stdout)["checks"])


def test_pi_missing_cli_never_creates_receipts(tmp_path: Path) -> None:
    with (
        patch.object(Path, "home", return_value=tmp_path),
        patch("shutil.which", return_value=None),
    ):
        assert "Pi CLI missing" in _doctor(False)
    assert not (tmp_path / ".local").exists()


def test_pi_doctor_checks_the_managed_release_without_repairing_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    package = Bundle("pi")
    selection = HostSelection("pi", removing=False, automatic=False)
    receipt = Transaction(selection).directory / "pi"
    name = "1.0-" + "a" * 64
    target = package.store / name
    archive = BytesIO()
    with ZipFile(archive, "w") as output:
        output.writestr("pi/index.ts", "native")
        output.writestr("package.json", '{"pi":{"extensions":["./pi/index.ts"]}}')
    with (
        patch("shutil.which", return_value="/usr/bin/pi"),
        patch.object(Host, "run", return_value="private-inventory") as inventory,
        patch.object(
            Bundle, "_verified_archive", return_value=(name, archive.getvalue())
        ),
    ):
        assert "lux install --plugins pi" in _doctor(False)
        assert not receipt.exists()
        receipt.parent.mkdir(parents=True)
        receipt.write_text(str(target))
        inventory.return_value = str(target)
        assert "lux install --plugins pi" in _doctor(False)
        assert not target.exists()
        target.mkdir(parents=True)
        manifest = target / "package.json"
        manifest.write_text('{"pi":{"skills":["./skills"]}}')
        assert "skills-only" in _doctor(False)
        with ZipFile(archive) as release:
            release.extractall(target)
        assert "Pi native extension" in _doctor(True)
        alias = f"{package.store}/./{name}"
        receipt.write_text(alias)
        inventory.return_value = alias
        assert "lux install --plugins pi" in _doctor(False)
        receipt.write_text(str(target))
        inventory.return_value = "private-inventory"
        assert "lux install --plugins pi" in _doctor(False)
        inventory.return_value = str(target)
        entry = target / "pi/index.ts"
        entry.write_text("modified")
        assert "lux install --plugins pi" in _doctor(False)
        assert entry.read_text() == "modified"
