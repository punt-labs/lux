"""A snapshot reply for another session or snapshot version is refused with both."""

from __future__ import annotations

import pytest

from punt_lux.terminal.snapshot import snapshot_version
from punt_lux.terminal.transfer import SnapshotTransfer


def test_a_snapshot_of_another_version_is_refused_naming_both_versions() -> None:
    transfer = SnapshotTransfer("shell")
    with pytest.raises(
        ValueError, match="snapshot identity/version mismatch"
    ) as caught:
        transfer.begin(
            {
                "session": "shell",
                "snapshot_version": "other-9.9",
                "channel": 1,
                "size": 10,
            }
        )
    assert snapshot_version() in str(caught.value)
    assert "other-9.9" in str(caught.value)


def test_a_snapshot_for_another_session_is_refused_naming_both_sessions() -> None:
    transfer = SnapshotTransfer("shell")
    with pytest.raises(
        ValueError, match="snapshot identity/version mismatch"
    ) as caught:
        transfer.begin(
            {
                "session": "other",
                "snapshot_version": snapshot_version(),
                "channel": 1,
                "size": 10,
            }
        )
    assert "'shell'" in str(caught.value)
    assert "'other'" in str(caught.value)


def test_a_hostile_snapshot_version_is_capped_and_escaped_in_the_error() -> None:
    transfer = SnapshotTransfer("shell")
    with pytest.raises(ValueError, match="mismatch") as caught:
        transfer.begin({"session": "shell", "snapshot_version": "x\n" + "y" * 4000})
    assert "\n" not in str(caught.value)
    assert len(str(caught.value)) < 400
