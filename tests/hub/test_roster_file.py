"""Private, bounded saved mesh state."""

from pathlib import Path

import pytest

from punt_lux.hub.mesh.roster_file import RosterFile


def test_file_is_private_and_replaces_whole_document(tmp_path: Path) -> None:
    path = tmp_path / "state"
    file = RosterFile(path)
    assert file.read() is None
    file.replace({"accepted": 1})
    assert path.stat().st_mode & 0o077 == 0
    file.replace({"new": True})
    assert file.read() == {"new": True}
    path.chmod(0o640)
    with pytest.raises(ValueError):
        file.read()
    file.clear()
    assert file.read() is None
