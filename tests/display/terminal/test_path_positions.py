"""The ways tools write a line after a path, and what is underlined and sent."""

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


@pytest.mark.parametrize(
    ("line", "underlined", "sent"),
    [
        ("src/app.py-13-    return 1", "src/app.py-13", "src/app.py:13"),
        ("src/app.py-13-return", "src/app.py-13", "src/app.py:13"),
        ("app.py-7-", "app.py-7", "app.py:7"),
        ("at src/app.ts(12,5): error", "src/app.ts(12,5)", "src/app.ts:12:5"),
        ("src/app.py(12): warning", "src/app.py(12)", "src/app.py:12"),
        ("app.py(12): warning", "app.py(12)", "app.py:12"),
        ("see src/app.py:12-20 for it", "src/app.py:12-20", "src/app.py:12"),
        ("src/app.py:12-20: note", "src/app.py:12-20", "src/app.py:12"),
        ("src/app.py:12:5-9", "src/app.py:12:5-9", "src/app.py:12:5"),
        ("Reading src/app.py...", "src/app.py", "src/app.py"),
        ("Reading src/app.py\u2026", "src/app.py", "src/app.py"),
        ("Checking src/app.py:12...", "src/app.py:12", "src/app.py:12"),
        ("in src/app.py's header", "src/app.py", "src/app.py"),
        ("in src/app.py\u2019s header", "src/app.py", "src/app.py"),
        ("docs/release-2-final.md", "docs/release-2-final.md", None),
        ("report(1).pdf", "report(1).pdf", None),
        ("src/app.py-13- 42", "src/app.py-13", "src/app.py:13"),
        ("src/app.py-13-\t42", "src/app.py-13", "src/app.py:13"),
        ("src/app.py-13-42", "src/app.py-13-42", None),
        ("config.yaml-2026-12-30.bak", "config.yaml-2026-12-30.bak", None),
        ("db.sql-2026-12-30.tar.gz", "db.sql-2026-12-30.tar.gz", None),
        ("app.py-2-way-merge.md", "app.py-2-way-merge.md", None),
        ("docs/notes.md-2024-01-plan.txt", "docs/notes.md-2024-01-plan.txt", None),
        ("src/App.vue-13-", "src/App.vue-13", "src/App.vue:13"),
        ("src/App.svelte-13-", "src/App.svelte-13", "src/App.svelte:13"),
        ("src/main.kts-4-x", "src/main.kts-4", "src/main.kts:4"),
    ],
)
def test_the_underline_and_what_is_sent(
    view: TerminalView, line: str, underlined: str, sent: str | None
) -> None:
    view.feed(line.encode())
    found = ScreenPath.at(view.term, (line.index(underlined) + 1, 0))
    assert found is not None
    ((_, first, last),) = found.spans
    assert (line[first : last + 1], found.text) == (underlined, sent or underlined)


@pytest.mark.parametrize("line", ["console.log(12)", "parse(3)"])
def test_a_call_with_a_number_is_no_path(view: TerminalView, line: str) -> None:
    view.feed(line.encode())
    assert [col for col in range(len(line)) if ScreenPath.at(view.term, (col, 0))] == []
