"""Which folder a named path is browsed in."""

from __future__ import annotations

from pathlib import Path

import pytest

from punt_lux_files.open_refused import OpenRefusedError
from punt_lux_files.open_target import OpenTarget


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path.resolve() / "home"
    folder.mkdir()
    monkeypatch.setenv("HOME", str(folder))
    return folder


def _file(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x")
    return path


def test_a_file_in_no_checkout_is_browsed_from_its_folder(home: Path) -> None:
    path = _file(home / "music/blue/01.mp3")

    target = OpenTarget.of(str(path))

    assert (target.root, target.path) == (path.parent, "01.mp3")


def test_a_path_in_a_checkout_is_browsed_from_it(home: Path) -> None:
    _file(home / "repo/.git/HEAD")
    path = _file(home / "repo/docs/a.md")

    target = OpenTarget.of(str(path))

    assert (target.root, target.path) == (home / "repo", "docs/a.md")


def test_a_checkout_holding_the_home_folder_is_not_used(home: Path) -> None:
    _file(home / ".git/HEAD")
    path = _file(home / "music/a.txt")

    assert OpenTarget.of(str(path)).root == home / "music"


@pytest.mark.parametrize("asked", ["~", "~/loose.txt", "~/..", "/"])
def test_the_home_folder_and_what_holds_it_are_refused(home: Path, asked: str) -> None:
    _file(home / "loose.txt")

    with pytest.raises(OpenRefusedError, match="home folder"):
        OpenTarget.of(asked)


@pytest.mark.parametrize(
    ("asked", "words"),
    [("~/nowhere", "does not exist"), ("~no-such-user-here/x", "does not exist")],
)
def test_a_missing_path_is_refused(home: Path, asked: str, words: str) -> None:
    with pytest.raises(OpenRefusedError, match=words):
        OpenTarget.of(asked)


def test_an_unreadable_file_is_refused(home: Path) -> None:
    path = _file(home / "music/a.txt")
    path.chmod(0o000)
    try:
        with pytest.raises(OpenRefusedError, match="permission denied"):
            OpenTarget.of(str(path))
    finally:
        path.chmod(0o600)


def test_a_folder_link_opens_what_it_leads_to(home: Path) -> None:
    _file(home / "real/a.txt")
    (home / "link").symlink_to(home / "real")

    assert OpenTarget.of("~/link").root == home / "real"


def test_a_heading_after_a_hash_is_taken_from_the_path(home: Path) -> None:
    path = _file(home / "music/notes.md")

    target = OpenTarget.of(f"{path}#terminals")

    assert (target.full, target.heading) == (path, "terminals")


def test_a_hash_in_a_name_that_exists_is_part_of_it(home: Path) -> None:
    path = _file(home / "music/take#2.md")

    assert (OpenTarget.of(str(path)).full, OpenTarget.of(str(path)).heading) == (
        path,
        "",
    )
    assert OpenTarget.of(f"{path}#solo").heading == "solo"


def test_a_missing_path_with_a_hash_is_refused_by_its_whole_name(home: Path) -> None:
    _file(home / "music/a.md")

    with pytest.raises(OpenRefusedError, match=r"take#2\.md does not exist"):
        OpenTarget.of("~/music/take#2.md")


@pytest.mark.parametrize(
    "name", ["a\nb.txt", "a\x1b[2Jb.txt", "a\u2028b.txt", "a\u202eb.txt"]
)
def test_a_name_that_would_rewrite_the_reply_is_refused(home: Path, name: str) -> None:
    _file(home / "music" / name)
    (home / "music/innocent.txt").symlink_to(name)

    with pytest.raises(OpenRefusedError) as refused:
        OpenTarget.of("~/music/innocent.txt")

    assert str(refused.value) == (
        "Not opened: its name is not UTF-8 or holds control characters."
    )


def test_a_name_with_an_emoji_presentation_selector_opens(home: Path) -> None:
    path = _file(home / "music/done \u2714\ufe0f.txt")

    assert OpenTarget.of(str(path)).full == path


@pytest.mark.parametrize(
    ("asked", "line"),
    [
        ("a.py", 0),
        ("a.py:12", 12),
        ("a.py:12:5", 12),
        ("a.py:12:", 12),
        ("a.py:12:5:", 12),
        ("a.py:0", 1),
        ("a.py:" + "9" * 40, 10**9),
    ],
    ids=["none", "line", "column", "grep", "compiler", "zero", "huge"],
)
def test_a_line_after_a_colon_is_split_off(home: Path, asked: str, line: int) -> None:
    _file(home / "src/a.py")

    target = OpenTarget.of(str(home / "src" / asked))

    assert (target.path, target.line) == ("a.py", line)


@pytest.mark.parametrize(
    ("asked", "path", "line"),
    [("log:12", "log:12", 0), ("log:12:5", "log:12", 5), ("log", "log", 0)],
)
def test_a_name_that_ends_like_a_line_opens_by_its_name(
    home: Path, asked: str, path: str, line: int
) -> None:
    _file(home / "src/log")
    _file(home / "src/log:12")

    target = OpenTarget.of(str(home / "src" / asked))

    assert (target.path, target.line) == (path, line)


@pytest.mark.parametrize("name", ["log:12:", "log:12:5:"])
def test_a_name_that_ends_like_a_printed_line_opens_by_its_name(
    home: Path, name: str
) -> None:
    _file(home / "src/log")
    _file(home / "src" / name)

    target = OpenTarget.of(str(home / "src" / name))

    assert (target.path, target.line) == (name, 0)


def test_a_line_on_a_name_that_holds_a_hash(home: Path) -> None:
    _file(home / "music/take#2.txt")

    target = OpenTarget.of(str(home / "music/take#2.txt:3"))

    assert (target.path, target.heading, target.line) == ("take#2.txt", "", 3)


def test_a_line_wins_over_a_heading_of_a_shorter_name(home: Path) -> None:
    _file(home / "music/take")
    _file(home / "music/take#2.txt")

    target = OpenTarget.of(str(home / "music/take#2.txt:3"))

    assert (target.path, target.heading, target.line) == ("take#2.txt", "", 3)


def test_a_line_on_a_missing_file_is_refused(home: Path) -> None:
    with pytest.raises(OpenRefusedError, match="does not exist"):
        OpenTarget.of("~/x.md:12")
