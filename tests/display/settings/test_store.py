"""SettingsStore -- what is read, what is written, and what a bad disk does."""

from __future__ import annotations

import itertools
import stat
import tomllib
from typing import TYPE_CHECKING

import pytest

from punt_lux.display.settings import (
    FRAME_NAMES,
    INTERFACE_FACE,
    INTERFACE_SIZE,
    OPACITY,
    TERMINAL_FACE,
    TERMINAL_SIZE,
    THEME,
    TILE_FRAMES,
    SettingsFile,
    SettingsStore,
)
from punt_lux.display.settings.split_positions import SplitPositions
from punt_lux.display.theme.lux_theme import LuxTheme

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


def _opened(
    path: Path, warnings: list[str], clock: Clock | None = None
) -> SettingsStore:
    def record(severity: ErrorSeverity, message: str, _context: str) -> None:
        warnings.append(f"{severity}: {message}")

    store = SettingsStore(Clock() if clock is None else clock)
    store.keep_in(SettingsFile(path), record)
    return store


def _on_disk(path: Path) -> dict[str, object]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


class TestWhatIsWritten:
    def test_a_missing_file_is_neither_an_error_nor_created(
        self, path: Path, warnings: list[str]
    ) -> None:
        _opened(path, warnings).choice(THEME)

        assert (warnings, path.exists()) == ([], False)

    def test_only_what_somebody_chose_is_written(
        self, path: Path, warnings: list[str]
    ) -> None:
        store = _opened(path, warnings)
        store.choice(THEME)
        store.choice(TILE_FRAMES).choose(False)

        assert _on_disk(path) == {"tile_frames": False}

    def test_the_file_is_private_to_the_user(
        self, path: Path, warnings: list[str]
    ) -> None:
        _opened(path, warnings).choice(THEME).choose("light")

        assert stat.S_IMODE(path.stat().st_mode) == 0o600

    def test_no_temporary_file_is_left(self, path: Path, warnings: list[str]) -> None:
        _opened(path, warnings).choice(THEME).choose("light")

        assert [p.name for p in path.parent.iterdir()] == ["display.toml"]

    def test_keys_this_version_does_not_know_are_kept(
        self, path: Path, warnings: list[str]
    ) -> None:
        path.parent.mkdir()
        path.write_text(
            'rooms = ["a", "b"]\nsince = 2026-01-02\n"odd key" = 1.5\n'
            '[later]\nnote = "x\\ty"\n'
        )
        before = _on_disk(path)

        _opened(path, warnings).choice(THEME).choose("light")

        assert _on_disk(path) == {**before, "theme": "light"}


class TestAKeyNoSettingHas:
    def test_it_is_named_in_a_warning_and_changes_nothing(
        self, path: Path, warnings: list[str]
    ) -> None:
        path.parent.mkdir()
        path.write_text("font_weight = 1.5\ninterface_size = 15.5\n")
        store = _opened(path, warnings)
        size = store.choice(INTERFACE_SIZE)

        store.report_unknown()

        [warning] = warnings
        assert "font_weight" in warning
        assert size.value == 15.5

    def test_a_file_of_known_settings_gives_no_warning(
        self, path: Path, warnings: list[str]
    ) -> None:
        path.parent.mkdir()
        path.write_text('theme = "light"\n')
        store = _opened(path, warnings)
        store.choice(THEME)

        store.report_unknown()

        assert warnings == []

    def test_a_saved_divider_not_yet_painted_is_not_an_unknown_key(
        self, path: Path, warnings: list[str]
    ) -> None:
        path.parent.mkdir()
        path.write_text('"split:files/browser" = 0.3\n')
        store = _opened(path, warnings)
        positions = SplitPositions(store)

        store.report_unknown()

        assert warnings == []
        assert positions.ratio("files", "browser", 0.5) == 0.3


class TestABadFile:
    def test_a_corrupt_file_gives_defaults_and_one_warning(
        self, path: Path, warnings: list[str]
    ) -> None:
        path.parent.mkdir()
        path.write_text("theme = = light\n")
        store = _opened(path, warnings)
        theme, tiles = store.choice(THEME), store.choice(TILE_FRAMES)

        assert (theme.value, tiles.value, len(warnings)) == ("dark", True, 1)

    def test_a_corrupt_file_is_set_aside_before_it_is_written_over(
        self, path: Path, warnings: list[str]
    ) -> None:
        path.parent.mkdir()
        path.write_text("theme = = light\n")

        _opened(path, warnings).choice(THEME).choose("light")

        assert path.with_name("display.toml.unread").read_text() == "theme = = light\n"

    def test_an_unreadable_file_gives_defaults_and_one_warning(
        self, path: Path, warnings: list[str]
    ) -> None:
        path.parent.mkdir()
        path.write_text('theme = "light"\n')
        path.chmod(0)

        theme = _opened(path, warnings).choice(THEME)

        assert (theme.value, len(warnings)) == ("dark", 1)

    @pytest.mark.parametrize(
        "line",
        [
            'theme = "sepia"',
            "theme = 3",
            'tile_frames = "no"',
            "opacity = 0.0",
            "opacity = true",
            "interface_size = 900",
            "interface_size = nan",
            'interface_size = "large"',
            'interface_face = "comic"',
            "terminal_size = 900",
            "terminal_size = 0",
            'terminal_size = "large"',
            'terminal_face = "comic"',
            "terminal_face = 3",
        ],
    )
    def test_one_bad_value_is_one_warning_and_the_rest_is_kept(
        self, path: Path, warnings: list[str], line: str
    ) -> None:
        path.parent.mkdir()
        path.write_text(f"{line}\nframe_names = false\n")
        store = _opened(path, warnings)

        held = {
            "theme": store.choice(THEME).value == "dark",
            "tile_frames": store.choice(TILE_FRAMES).value is True,
            "opacity": store.choice(OPACITY).value == 1.0,
            "interface_size": store.choice(INTERFACE_SIZE).value
            == INTERFACE_SIZE.default,
            "interface_face": store.choice(INTERFACE_FACE).value == "inter",
            "terminal_size": store.choice(TERMINAL_SIZE).value == TERMINAL_SIZE.default,
            "terminal_face": store.choice(TERMINAL_FACE).value == "jetbrains_mono",
        }
        names = store.choice(FRAME_NAMES).value

        assert (held[line.split()[0]], names, len(warnings)) == (True, False, 1)


def test_the_theme_setting_names_the_themes_offered() -> None:
    assert THEME.names == tuple(theme.name for theme in LuxTheme.offered())


class TestASaveThatFails:
    @pytest.fixture
    def blocked(self, path: Path) -> Path:
        """Put a file where the settings directory has to be."""
        path.parent.write_text("")
        return path

    def test_the_change_still_takes_effect_with_one_warning(
        self, blocked: Path, warnings: list[str]
    ) -> None:
        store = _opened(blocked, warnings)
        warnings.clear()  # the unreadable path has its own warning
        theme = store.choice(THEME)

        theme.choose("light")
        theme.choose("dark")
        theme.choose("light")

        assert theme.value == "light"
        assert len(warnings) == 1
        assert "restart" in warnings[0]

    def test_it_is_retried_with_a_capped_backoff_until_it_works(
        self, path: Path, warnings: list[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        clock = Clock()
        store = _opened(path, warnings, clock)
        tried: list[float] = []
        write = SettingsFile.write
        failures = [True]

        def flaky(file: SettingsFile, entries: dict[str, object]) -> None:
            tried.append(clock.now)
            if failures[0]:
                raise OSError("disk full")
            write(file, entries)

        monkeypatch.setattr(SettingsFile, "write", flaky)
        store.choice(THEME).choose("light")
        for _second in range(250):
            clock.now += 1.0
            store.retry_if_due()
        failures[0] = False
        clock.now += 60.0
        store.retry_if_due()
        clock.now += 600.0
        store.retry_if_due()

        waits = [b - a for a, b in itertools.pairwise(tried)]
        assert waits[:8] == [1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 60.0, 60.0]
        assert _on_disk(path) == {"theme": "light"}
        assert tried[-1] == 310.0
        assert len(warnings) == 1


class TestAfterTheBadFileIsDeleted:
    def test_the_next_choice_is_saved(self, path: Path, warnings: list[str]) -> None:
        path.parent.mkdir()
        path.write_text("theme = = light\n")
        store = _opened(path, warnings)
        theme = store.choice(THEME)
        path.unlink()

        theme.choose("light")

        assert _on_disk(path) == {"theme": "light"}


class TestASaveOwedAtExit:
    def test_it_is_tried_at_once_whatever_the_wait(
        self, path: Path, warnings: list[str]
    ) -> None:
        store = _opened(path, warnings)
        path.parent.write_text("")  # a file where the directory has to be
        store.choice(THEME).choose("light")
        path.parent.unlink()

        store.save_owed()

        assert _on_disk(path) == {"theme": "light"}

    def test_nothing_is_written_when_nothing_is_owed(
        self, path: Path, warnings: list[str]
    ) -> None:
        store = _opened(path, warnings)
        store.choice(THEME)

        store.save_owed()

        assert not path.exists()


class TestAHandEditWhileRunning:
    def test_it_is_kept_when_the_next_choice_is_saved(
        self, path: Path, warnings: list[str]
    ) -> None:
        store = _opened(path, warnings)
        tiles, size = store.choice(TILE_FRAMES), store.choice(INTERFACE_SIZE)
        store.choice(THEME).choose("light")
        path.write_text('theme = "light"\ninterface_size = 15.5\n')

        tiles.choose(False)

        assert _on_disk(path) == {
            "theme": "light",
            "interface_size": 15.5,
            "tile_frames": False,
        }
        assert (
            size.value == INTERFACE_SIZE.default
        )  # a hand edit takes effect at the next start

    def test_an_edit_wins_over_a_choice_already_saved(
        self, path: Path, warnings: list[str]
    ) -> None:
        store = _opened(path, warnings)
        theme, tiles = store.choice(THEME), store.choice(TILE_FRAMES)
        theme.choose("light")
        path.write_text('theme = "dark"\n')

        tiles.choose(False)

        assert _on_disk(path) == {"theme": "dark", "tile_frames": False}

    def test_a_bad_file_corrected_by_hand_is_not_set_aside(
        self, path: Path, warnings: list[str]
    ) -> None:
        path.parent.mkdir()
        path.write_text("theme = = light\n")
        store = _opened(path, warnings)
        path.write_text("interface_size = 15.5\n")

        store.choice(TILE_FRAMES).choose(False)

        assert _on_disk(path) == {"interface_size": 15.5, "tile_frames": False}
        assert [p.name for p in path.parent.iterdir()] == ["display.toml"]

    def test_a_file_gone_unreadable_is_a_failed_save(
        self, path: Path, warnings: list[str]
    ) -> None:
        clock = Clock()
        store = _opened(path, warnings, clock)
        theme = store.choice(THEME)
        path.parent.mkdir()
        path.write_text("interface_size = 15.5\n")
        path.chmod(0)

        theme.choose("light")

        assert (theme.value, len(warnings)) == ("light", 1)
        path.chmod(0o600)
        clock.now += 1.0
        store.retry_if_due()
        assert _on_disk(path) == {"interface_size": 15.5, "theme": "light"}


class TestASecondBadFile:
    def test_it_does_not_overwrite_the_first_one_set_aside(
        self, path: Path, warnings: list[str]
    ) -> None:
        path.parent.mkdir()
        theme = _opened(path, warnings).choice(THEME)
        for text, name in (("first = =\n", "light"), ("second = =\n", "dark")):
            path.write_text(text)
            theme.choose(name)

        kept = [
            path.with_name(f"display.toml.{suffix}").read_text()
            for suffix in ("unread", "unread.1")
        ]
        assert kept == ["first = =\n", "second = =\n"]
