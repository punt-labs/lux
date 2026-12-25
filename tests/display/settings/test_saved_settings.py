"""SavedSettings -- what reaches the file, and what a bad disk does."""

from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

import pytest

from punt_lux.display.settings.saved_settings import SavedSettings
from punt_lux.display.settings.settings_file import SettingsFile

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.display.display_log import ErrorSeverity


class Clock:
    """A clock the test moves."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "lux" / "display.toml"


@pytest.fixture
def warnings() -> list[str]:
    return []


def _opened(path: Path, warnings: list[str], clock: Clock) -> SavedSettings:
    def record(severity: ErrorSeverity, message: str, _context: str) -> None:
        warnings.append(f"{severity}: {message}")

    saved = SavedSettings(clock)
    saved.open(SettingsFile(path), record)
    return saved


def _on_disk(path: Path) -> dict[str, object]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def test_a_hand_edit_is_kept_over_a_choice_already_saved(
    path: Path, warnings: list[str]
) -> None:
    saved = _opened(path, warnings, Clock())
    saved.choose("a", 1)
    path.write_text("a = 2\nb = 3\n")

    saved.choose("c", 4)

    assert _on_disk(path) == {"a": 2, "b": 3, "c": 4}


def test_an_unreadable_file_is_set_aside_before_the_next_write(
    path: Path, warnings: list[str]
) -> None:
    path.parent.mkdir()
    path.write_text("a = = 1\n")
    saved = _opened(path, warnings, Clock())

    saved.choose("b", 2)

    assert path.with_name("display.toml.unread").read_text() == "a = = 1\n"
    assert _on_disk(path) == {"b": 2}
    assert len(warnings) == 2  # one when it was read, one when it was set aside


def test_a_failed_write_is_reported_once_and_retried(
    path: Path, warnings: list[str]
) -> None:
    clock = Clock()
    saved = _opened(path, warnings, clock)
    path.parent.write_text("")  # a file where the directory has to be
    saved.choose("a", 1)
    clock.now += 1.0
    saved.retry_if_due()
    path.parent.unlink()

    clock.now += 2.0
    saved.retry_if_due()

    assert _on_disk(path) == {"a": 1}
    assert len(warnings) == 1


def test_a_file_gone_bad_while_running_is_set_aside_and_reported(
    path: Path, warnings: list[str]
) -> None:
    path.parent.mkdir()
    path.write_text("a = 1\n")
    saved = _opened(path, warnings, Clock())
    path.write_text("b = = 1.5\n")

    saved.choose("c", 2)

    unread = path.with_name("display.toml.unread")
    assert _on_disk(path) == {"a": 1, "c": 2}
    assert unread.read_text() == "b = = 1.5\n"
    assert len(warnings) == 1
    assert str(unread) in warnings[0]


def test_a_later_hand_edit_beats_a_choice_already_saved(
    path: Path, warnings: list[str]
) -> None:
    saved = _opened(path, warnings, Clock())
    saved.choose("opacity", 0.5)
    path.write_text("opacity = 0.6\n")

    saved.choose("tile_frames", False)

    assert _on_disk(path) == {"opacity": 0.6, "tile_frames": False}
    assert _opened(path, warnings, Clock()).held()["opacity"] == 0.6


def test_one_running_copy_does_not_undo_a_later_choice_of_another(
    path: Path, warnings: list[str]
) -> None:
    first = _opened(path, warnings, Clock())
    second = _opened(path, warnings, Clock())
    first.choose("theme", "light")
    second.choose("theme", "dark")

    first.choose("frame_names", False)

    assert _on_disk(path) == {"theme": "dark", "frame_names": False}


def test_a_choice_not_yet_saved_is_laid_over_a_later_hand_edit(
    path: Path, warnings: list[str]
) -> None:
    clock = Clock()
    path.parent.mkdir()
    path.write_text("a = 1\n")
    saved = _opened(path, warnings, clock)
    path.parent.chmod(0o500)  # readable, but nothing can be written beside it
    saved.choose("a", 2)
    path.parent.chmod(0o700)
    path.write_text("a = 1\nb = 3\n")

    clock.now += 1.0
    saved.retry_if_due()

    assert _on_disk(path) == {"a": 2, "b": 3}


def test_what_was_saved_survives_a_write_that_fails_after_setting_aside(
    path: Path, warnings: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = Clock()
    path.parent.mkdir()
    path.write_text("a = 1\n")
    saved = _opened(path, warnings, clock)
    path.write_text("broken = =\n")
    with monkeypatch.context() as patch:
        patch.setattr(SettingsFile, "write", _disk_full)
        saved.choose("c", 2)

    clock.now += 1.0
    saved.retry_if_due()

    assert _on_disk(path) == {"a": 1, "c": 2}


def _disk_full(_file: SettingsFile, _entries: object) -> None:
    raise OSError("disk full")
