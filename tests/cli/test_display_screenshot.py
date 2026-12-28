"""``lux display screenshot`` saves the returned picture on this machine."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

from typer.testing import CliRunner

from punt_lux.cli.__main__ import app
from tests.picture_double import picture

if TYPE_CHECKING:
    import pytest


def test_the_command_saves_the_picture_here_and_prints_its_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("LUX_SOCKET", str(tmp_path / "display.sock"))
    client = MagicMock()
    client.sync.screenshot.return_value = picture()

    with patch("punt_lux.client.facade.LuxClient.for_identity", return_value=client):
        result = CliRunner().invoke(app, ["display", "screenshot"])

    saved = Path(result.output.strip())
    assert saved.parent == tmp_path / "screenshots"
    assert saved.read_bytes() == picture().data
