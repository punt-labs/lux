"""Which text on a terminal's screen reads as a file path, and what is sent."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from punt_lux.display.terminal.screen_path import ScreenPath
from punt_lux.display.terminal.view import TerminalView


@pytest.fixture
def view() -> Iterator[TerminalView]:
    terminal = TerminalView(100, 6)
    yield terminal
    terminal.close()


def _at(view: TerminalView, col: int, row: int = 0) -> ScreenPath | None:
    return ScreenPath.at(view.term, (col, row))


@pytest.mark.parametrize(
    ("line", "on", "sent"),
    [
        ("/home/a/x.py", "home", "/home/a/x.py"),
        ("~/x/notes.md", "notes", "~/x/notes.md"),
        ("./run.sh", "run", "./run.sh"),
        ("../lib/a.py", "lib", "../lib/a.py"),
        ("see src/app.py now", "src", "src/app.py"),
        ("README.md", "README", "README.md"),
        ("app.py:12", "app", "app.py:12"),
        ("app.py:12:5:", "app", "app.py:12:5"),
        ("--file=src/a.py", "src", "src/a.py"),
        ("/tmp/runs/seed=42/results.log", "runs", "/tmp/runs/seed=42/results.log"),
        ("/tmp/runs/seed=42/results.log", "42", "/tmp/runs/seed=42/results.log"),
        ("--out=/tmp/seed=42/a.log", "tmp", "/tmp/seed=42/a.log"),
        ("--define=log=src/a.log", "src", "src/a.log"),
        ("'a.py'", "a.py", "a.py"),
        ("(a.py)", "a.py", "a.py"),
        ("a.py, then", "a.py", "a.py"),
        ("src/", "src", "src/"),
        (".gitignore", "git", ".gitignore"),
        ("Makefile", "Make", "Makefile"),
        ("a/src/x.py", "x.py", "a/src/x.py"),
        ("b/src/x.py", "x.py", "b/src/x.py"),
        ("src/app.py:12:import os", "src", "src/app.py:12"),
        ("src/app.py:12:5:text", "src", "src/app.py:12:5"),
        ("src/app.py:12:x=1", "app", "src/app.py:12"),
        ("src/app.py:import", "src", "src/app.py"),
        ("Read(src/app.py)", "src", "src/app.py"),
        ("Update(src/app.py)", "app", "src/app.py"),
        ("Read(src/app.py, 10)", "src", "src/app.py"),
        ("app/(group)/page.tsx", "page", "app/(group)/page.tsx"),
        ("app/[id]/page.tsx", "page", "app/[id]/page.tsx"),
        ("(group)/page.tsx", "page", "(group)/page.tsx"),
        ("[guide](docs/guide.md)", "docs", "docs/guide.md"),
        ("**src/app.py**", "src", "src/app.py"),
        ("`cat src/app.py`", "src", "src/app.py"),
        ("report(1).pdf", "report", "report(1).pdf"),
        ('File "/a/b.py", line 5', "a/b", "/a/b.py"),
    ],
)
def test_a_path_is_found_and_sent_as_written(
    view: TerminalView, line: str, on: str, sent: str
) -> None:
    view.feed(line.encode())
    found = _at(view, line.index(on))
    assert found is not None
    assert found.text == sent


@pytest.mark.parametrize(
    "line",
    [
        "a/b",
        "and/or",
        "3/4",
        "12:30",
        "v1.2",
        "example.com",
        "user@host:path",
        "foo:bar",
        "/",
        "//",
        "/help",
        "@scope/package",
        "e.g. this",
        "plain words here",
        "src/\u2026/app.py",
        "src/.../app.py",
        "\u2026/app.py",
        "src/...",
        "src/punt_lux/disp...",
        "src/punt_lux/disp\u2026",
        "see https://x.dev/a.py",
        '"src/a b.py"',
        "'src/a b.py'",
    ],
)
def test_other_text_is_no_path_anywhere(view: TerminalView, line: str) -> None:
    view.feed(line.encode())
    assert [col for col in range(len(line)) if _at(view, col)] == []


@pytest.mark.parametrize(
    ("line", "on"),
    [
        ("src/app.py:import", "import"),
        ("src/app.py:12:import", "import"),
        ("Read(src/app.py)", "Read"),
        ("[guide](docs/guide.md)", "guide]"),
        ("--file=src/a.py", "file"),
    ],
)
def test_the_dropped_part_is_not_the_path(
    view: TerminalView, line: str, on: str
) -> None:
    view.feed(line.encode())
    assert _at(view, line.index(on)) is None


def test_the_underline_covers_the_path_and_its_line(view: TerminalView) -> None:
    view.feed(b"x Read(src/app.py:12) y")
    found = _at(view, 8)
    assert found is not None
    assert found.spans == ((0, 7, 19),)


def test_a_path_wrapped_over_rows_is_one_path() -> None:
    view = TerminalView(20, 6)
    view.feed(b"at: /home/someone/project/src/app.py")
    found = _at(view, 2, 1)
    view.close()
    assert found is not None
    assert found.text == "/home/someone/project/src/app.py"


def test_a_very_long_run_holds_no_path_past_its_reach() -> None:
    view = TerminalView(100, 60)
    view.feed(b"x/" * 1500 + b"a.py")
    assert _at(view, 0, 25) is None
    view.close()
