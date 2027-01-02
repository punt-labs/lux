"""terminals.toml: each broken-file case, and the once-a-second look."""

from __future__ import annotations

import logging
import os
import tomllib
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from punt_lux.pty.launcher import Launcher
from punt_lux.pty.launcher_catalogue import LauncherCatalogue
from punt_lux.pty.launcher_file import FileReading, LauncherFile
from punt_lux.pty.session_refusal import SessionNotFoundError, SessionRejectedError
from punt_lux.wire.stream.control_fields import ControlError
from punt_lux.wire.stream.launcher_requests import LauncherListing
from punt_lux.wire.stream.reply_envelope import ReplyEnvelope

GOOD = '[[launcher]]\nname = "claude"\ncommand = "claude"\ncwd = "~/Coding"\n'
HTOP = '[[launcher]]\nname = "htop"\ncommand = "htop"\n'


class Clock:
    """A clock a test moves by hand."""

    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class Listed:
    """A catalogue over one file in a temporary directory."""

    def __init__(self, directory: Path, text: str = GOOD) -> None:
        self.path = directory / "terminals.toml"
        self.path.write_text(text)
        self.clock = Clock()
        self.catalogue = LauncherCatalogue(LauncherFile(self.path), self.clock)

    def names(self) -> list[str]:
        return [entry.name for entry in self.catalogue.listing()]


def _not_toml(path: Path) -> None:
    path.write_text("[[launcher]\n")


def _not_an_array(path: Path) -> None:
    path.write_text('[launcher]\nname = "x"\n')


def _unreadable(path: Path) -> None:
    path.chmod(0)


def _world_writable(path: Path) -> None:
    path.chmod(0o666)


def _a_fifo(path: Path) -> None:
    path.unlink()
    os.mkfifo(path)


@pytest.mark.parametrize(
    "damage", [_not_toml, _not_an_array, _unreadable, _world_writable, _a_fifo]
)
def test_a_broken_file_keeps_the_last_good_entries(
    tmp_path: Path, damage: Callable[[Path], None], caplog: pytest.LogCaptureFixture
) -> None:
    listed = Listed(tmp_path)
    damage(listed.path)
    assert listed.names() == ["claude"]
    assert listed.names() == ["claude"]
    (record,) = caplog.records  # once per file version
    assert record.levelno == logging.WARNING


def test_a_file_owned_by_another_user_is_refused(tmp_path: Path) -> None:
    listed = Listed(tmp_path)
    listed.path.write_text(HTOP)
    with patch("punt_lux.pty.launcher_file.os.getuid", return_value=os.getuid() + 1):
        assert listed.names() == ["claude"]


def test_a_group_writable_file_is_accepted(tmp_path: Path) -> None:
    listed = Listed(tmp_path)
    listed.path.write_text(HTOP)
    listed.path.chmod(0o664)
    assert listed.names() == ["htop"]


def test_a_broken_file_at_start_lists_the_shell_alone(tmp_path: Path) -> None:
    listed = Listed(tmp_path, "nonsense =")
    assert listed.names() == []
    assert listed.catalogue.resolve("") == Launcher.SHELL


def test_a_repaired_file_loads(tmp_path: Path) -> None:
    listed = Listed(tmp_path, "nonsense =")
    listed.path.write_text(HTOP)
    assert listed.names() == ["htop"]


def test_a_deleted_file_empties_the_list(tmp_path: Path) -> None:
    listed = Listed(tmp_path)
    listed.path.unlink()
    assert listed.names() == []


@pytest.mark.parametrize(
    "entry",
    [
        'name = "bad"\ncomand = "x"',
        'name = "New terminal"',
        'name = ""',
        'command = "x"',
        f'name = "{"n" * 60}"',
        'name = "claude"\ncommand = "other"',
        'name = "bad"\ncommand = 3',
        'name = "bad"\ncwd = ["x"]',
        'name = "bad\\u001f"',
        'name = "bad"\ncommand = "a\\u0000b"',
        'name = "bad"\nhosts = "pembroke"',
        'name = "bad"\nhosts = []',
        'name = "bad"\nhosts = [1]',
        'name = "bad"\nfolder = 1',
        'name = "bad"\nfolder = ""',
        'name = "bad"\nfolder = "  "',
        'name = "bad"\nfolder = "a/b"',
        'name = "bad"\nproject = "relative"',
        'name = "bad"\nproject = "/tmp/project"\nfolder = "Tools"',
        'name = "bad"\nproject = "/tmp/project"\ncwd = "/tmp"',
        'name = "bad"\nfolder = "a\\u001fb"',
        f'name = "bad"\nfolder = "{"n" * 65}"',
    ],
)
def test_one_bad_entry_is_skipped_alone(
    tmp_path: Path, entry: str, caplog: pytest.LogCaptureFixture
) -> None:
    listed = Listed(tmp_path, f"{GOOD}[[launcher]]\n{entry}\n{HTOP}")
    assert listed.names() == ["claude", "htop"]
    assert "launcher 2" in caplog.text


def test_folders_follow_host_filtering_and_survive_round_trip(tmp_path: Path) -> None:
    text = GOOD + HTOP + 'folder="System"\nhosts=["atlas"]\n'
    path = Listed(tmp_path, text).path
    atlas = LauncherCatalogue(LauncherFile(path), host="atlas")
    entry = atlas.resolve("htop")
    assert Launcher.from_table(tomllib.loads(entry.to_toml())["launcher"][0]) == entry
    result = atlas.report().to_result()
    assert result["folders"] == ["", "System"]
    assert LauncherListing.from_result(result).folders == ("", "System")
    other = LauncherCatalogue(LauncherFile(path), host="other")
    assert "folders" not in other.report().to_result()


@pytest.mark.parametrize("folders", ["Tools", None, [1], ["A/B"], ["Tools", "Extra"]])
def test_folder_replies_must_match_file_launchers(folders: object) -> None:
    result = LauncherListing(("Editor", "Runtime"), added_count=1).to_result()
    result["folders"] = folders
    with pytest.raises(ControlError, match="folder"):
        LauncherListing.from_result(result)


def test_same_name_selects_exact_destination_after_reorder_and_removal(
    tmp_path: Path,
) -> None:
    entries = [
        f'[[launcher]]\nname="Git"\n{scope}\ncommand="echo {i}"\n'
        for i, scope in enumerate(
            (
                'project="~/work/lux"',
                'project="~/work/biff"',
                'folder="A"',
                'folder="B"',
            )
        )
    ]
    listed = Listed(tmp_path, "".join(entries))
    assert listed.names() == ["Git"] * 4
    catalogue = listed.catalogue
    with pytest.raises(SessionRejectedError, match="ambiguous"):
        catalogue.resolve("Git")
    menu = LauncherListing.from_result(catalogue.report().to_result())
    keys = [menu.key(i) for i in range(4)]
    assert len(set(keys)) == 4
    assert catalogue.resolve(keys[0]).directory(str(Path.home())) == str(
        Path.home() / "work/lux"
    )
    listed.path.write_text("".join(reversed(entries)))
    assert [catalogue.resolve(k).command for k in keys] == [
        f"echo {i}" for i in range(4)
    ]
    listed.path.write_text(entries[1])
    with pytest.raises(SessionNotFoundError):
        catalogue.resolve(keys[0])
    assert catalogue.resolve(keys[1]).command == "echo 1"


def test_explicit_default_folder_clashes_and_project_paths_are_normalized(
    tmp_path: Path,
) -> None:
    git = '[[launcher]]\nname="Git"\n'
    entries = [
        git,
        git + 'folder="Terminals"\n',
        git + 'project="~/work/lux/"\n',
        git + f'project="{Path.home()}/work/lux"\n',
    ]
    listed = Listed(tmp_path, "".join(entries))
    assert listed.names() == ["Git", "Git"]
    assert len(listed.catalogue.problems) == 2
    project = listed.catalogue.entries[1]
    assert (
        Launcher.from_table(tomllib.loads(project.to_toml())["launcher"][0]) == project
    )


def test_the_gate_key_is_not_a_problem(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    listed = Listed(tmp_path, f"allow_runtime_launchers = true\n{HTOP}")
    assert listed.names() == ["htop"]
    assert not caplog.records


def test_the_loop_looks_at_most_once_a_second(tmp_path: Path) -> None:
    listed = Listed(tmp_path)
    file = LauncherFile(listed.path)
    with patch.object(file, "read", wraps=file.read) as read:
        catalogue = LauncherCatalogue(file, listed.clock)
        for _ in range(100):
            listed.clock.now += 0.005
            catalogue.refresh()
        assert read.call_count == 1
        listed.clock.now += 1.0
        catalogue.refresh()
        assert read.call_count == 2


def test_resolving_looks_at_once(tmp_path: Path) -> None:
    listed = Listed(tmp_path)
    listed.path.write_text(HTOP)
    assert listed.catalogue.resolve("htop").command == "htop"
    with pytest.raises(SessionNotFoundError, match="unknown launcher 'claude'"):
        listed.catalogue.resolve("claude")


@pytest.mark.parametrize(
    ("cwd", "expected"),
    [
        ("", ""),
        ("~", "/home/u"),
        ("~/Coding", "/home/u/Coding"),
        ("/srv", "/srv"),
        ("src", "/home/u/src"),
    ],
)
def test_the_directory_is_taken_from_the_users_home(cwd: str, expected: str) -> None:
    assert Launcher("x", "x", cwd).directory("/home/u") == expected


def test_a_file_over_16_kib_is_a_problem_and_is_not_read_whole(
    tmp_path: Path,
) -> None:
    listed = Listed(tmp_path)
    listed.path.write_text(GOOD + "#" * (1024 * 1024))
    assert listed.names() == ["claude"]
    (problem,) = listed.catalogue.problems
    assert "larger than 16 KiB" in problem


def _inline(names: list[str]) -> str:
    """Return the densest way to list ``names``, filled to the file's limit."""
    entries: list[str] = []
    size = len("launcher=[]")
    for name in names:
        entry = f"{{name='{name}'}},"
        size += len(entry.encode())
        if size > LauncherFile.MAX_BYTES:
            break
        entries.append(entry)
    return f"launcher=[{''.join(entries)}]"


@pytest.mark.parametrize(
    "names",
    [
        [f"{n:x}" for n in range(3000)],
        [f"{n:059d}" for n in range(3000)],
        [f"{n:04d}" + "\U0001f600" * 55 for n in range(3000)],
    ],
    ids=["many-short", "long", "four-byte"],
)
def test_the_longest_list_a_file_can_hold_fits_one_reply(
    tmp_path: Path, names: list[str]
) -> None:
    listed = Listed(tmp_path, _inline(names))
    report = listed.catalogue.report()
    assert report.problem_count == 0
    assert len(report.names) > 50
    assert ReplyEnvelope.encode({"id": 2, "ok": True, "result": report.to_result()})


def test_other_hosts_project_paths_do_not_use_the_local_reply_budget(
    tmp_path: Path,
) -> None:
    path = tmp_path / "terminals.toml"
    long_path = "/" + "\\" * 9000
    path.write_text(
        GOOD + f"[[launcher]]\nname='Git'\nproject='{long_path}'\nhosts=['remote']\n"
    )
    local = LauncherCatalogue(LauncherFile(path), host="local").report()
    assert local.names == ("claude",)
    assert local.elsewhere_count == 1
    assert (
        LauncherCatalogue(LauncherFile(path), host="remote").report().problem_count == 1
    )


def test_names_too_long_to_list_together_are_a_file_problem(tmp_path: Path) -> None:
    # A backslash is one byte in the file and two in the reply.
    listed = Listed(tmp_path, _inline([f"{n:04d}" + "\\" * 55 for n in range(3000)]))
    assert listed.names() == []
    assert "too long together" in listed.catalogue.problems[0]


def test_more_problems_than_fit_are_counted_in_full(tmp_path: Path) -> None:
    listed = Listed(tmp_path, "[[launcher]]\n" * 1000)
    report = listed.catalogue.report()
    reply = ReplyEnvelope.encode({"id": 2, "ok": True, "result": report.to_result()})
    sent = LauncherListing.from_result(report.to_result())
    assert sent.problem_count == 1000
    assert 0 < len(sent.problems) < 1000
    assert len(reply) <= 16 * 1024


def test_the_report_names_the_file_from_the_users_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    listed = Listed(tmp_path, "[[launcher]]\n")
    assert listed.catalogue.report().path == "~/terminals.toml"


def test_a_directory_in_its_place_leaks_no_descriptor(tmp_path: Path) -> None:
    listed = Listed(tmp_path)
    listed.path.unlink()
    listed.path.mkdir()
    before = len(list(Path("/dev/fd").iterdir()))
    for change in range(5):  # each change to the directory is a new version
        (listed.path / str(change)).touch()
        listed.names()
    assert len(list(Path("/dev/fd").iterdir())) == before
    assert "cannot be read" in listed.catalogue.problems[0]


def test_a_file_made_yours_again_is_read(tmp_path: Path) -> None:
    """A change of owner alone leaves time, size, inode and mode as they were."""
    listed = Listed(tmp_path)
    listed.names()
    listed.path.write_text(HTOP)
    real = listed.path.stat()
    fields = ("st_mtime_ns", "st_size", "st_ino", "st_mode")
    theirs = SimpleNamespace(
        st_uid=real.st_uid + 1, **{name: getattr(real, name) for name in fields}
    )
    reader = LauncherFile(listed.path)
    other_user = patch("punt_lux.pty.launcher_file.os.getuid", return_value=-1)
    with patch.object(Path, "stat", return_value=theirs), other_user:
        refused = reader.read(FileReading())
    fixed = reader.read(refused)

    assert refused.problems
    assert [entry.name for entry in fixed.entries] == ["htop"]


def test_a_link_to_a_missing_file_keeps_the_entries_and_says_so(
    tmp_path: Path,
) -> None:
    listed = Listed(tmp_path)
    assert listed.names() == ["claude"]
    listed.path.unlink()
    listed.path.symlink_to(tmp_path / "gone.toml")
    reader = LauncherFile(listed.path)

    reading = reader.read(FileReading((1,), (Launcher("claude"),)))

    assert [entry.name for entry in reading.entries] == ["claude"]
    assert reading.problems == (
        "it links to a file that does not exist; fix the link or remove it",
    )
    assert reader.read(reading) is reading


@pytest.mark.parametrize(
    "text",
    [
        '"a\\u001bb" = 1\n',
        '[[launcher]]\nname = "x"\n"a\\u001bb" = 1\n',
    ],
    ids=["top", "entry"],
)
def test_a_control_character_in_a_key_is_escaped(tmp_path: Path, text: str) -> None:
    path = tmp_path / "terminals.toml"
    path.write_text(text)

    (problem,) = LauncherFile(path).read(FileReading()).problems

    assert "\x1b" not in problem
    assert "a\\x1bb" in problem
