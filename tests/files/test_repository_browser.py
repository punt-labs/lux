"""What one browser shows, with no Hub."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from operator import methodcaller
from pathlib import Path
from typing import cast
from urllib.parse import unquote

import pytest

from punt_lux.display.theme.palette import Palette
from punt_lux.kernel.checkout import Checkout
from punt_lux.kernel.home_paths import LuxHome
from punt_lux.wire.model.elements.text import TextElement
from punt_lux_files import BrowserState
from punt_lux_files.browser_frame import BrowserFrame
from punt_lux_files.checkout_entry import CheckoutEntry
from punt_lux_files.press import Press
from punt_lux_files.remembered_view import RememberedView
from punt_lux_files.repository_browser import RepositoryBrowser


def _git(*args: str, cwd: Path) -> None:
    identity = ("-c", "user.name=t", "-c", "user.email=t@example.com")
    command = ("/usr/bin/env", "git", *identity, *args)
    subprocess.run(command, cwd=cwd, check=True)


_needs_any_name = pytest.mark.skipif(
    sys.platform == "darwin", reason="macOS refuses a name that is not UTF-8"
)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    (root / "docs/README.md").write_text("# Docs\n")
    (root / "docs/guide.md").write_text("# Guide\n")
    (root / "src").mkdir()
    (root / "src/main.py").write_text("print()\n")
    _git("init", "-q", cwd=root)
    return root


@pytest.fixture
def browser(repo: Path, tmp_path: Path) -> RepositoryBrowser:
    state = BrowserState(LuxHome(tmp_path / "home/.punt-labs/lux"))
    (tmp_path / "home").mkdir()
    found = RepositoryBrowser(repo, RememberedView(state, repo))
    found.open()
    return found


def _elements(browser: RepositoryBrowser) -> dict[str, dict[str, object]]:
    found: dict[str, dict[str, object]] = {}
    pending = list(browser.request().elements)
    while pending:
        element = pending.pop()
        found[str(element["id"])] = element
        pending.extend(cast("list[dict[str, object]]", element.get("children", [])))
    return found


def test_with_no_readme_the_page_says_to_choose(browser: RepositoryBrowser) -> None:
    page = _elements(browser)["choose"]

    assert page["content"] == "Choose a file in the tree."


def test_a_folder_click_shows_its_readme(browser: RepositoryBrowser) -> None:
    browser.choose("docs")

    assert "page:docs/README.md" in _elements(browser)


def test_a_folder_without_a_readme_keeps_the_page(
    browser: RepositoryBrowser,
) -> None:
    browser.choose("docs/guide.md")

    browser.choose("src")

    elements = _elements(browser)
    assert "page:docs/guide.md" in elements
    assert elements["tree"]["selected_node_ids"] == ["src"]


def test_back_to_a_deleted_file_says_why_and_stays(
    browser: RepositoryBrowser, repo: Path
) -> None:
    browser.choose("docs/guide.md")
    browser.choose("src/main.py")
    (repo / "docs/guide.md").unlink()

    browser.back()

    elements = _elements(browser)
    assert "page:src/main.py" in elements
    assert elements["refusal"]["content"] == (
        "Not opened: docs/guide.md does not exist."
    )


def test_a_heading_link_is_left_to_the_display(browser: RepositoryBrowser) -> None:
    press = Press.published("files.link", {"href": "#x", "element_id": "page:a.md"})

    assert press.apply(browser) is False


def test_an_unreadable_state_file_is_never_overwritten(
    repo: Path, tmp_path: Path
) -> None:
    home = LuxHome(tmp_path / "home/.punt-labs/lux")
    saved = home.root / "files.json"
    saved.mkdir(parents=True)  # reading a directory fails as any I/O error would
    memory = RememberedView(BrowserState(home), repo)
    browser = RepositoryBrowser(repo, memory)

    browser.open()

    assert browser.is_open
    assert saved.is_dir()


def test_a_worktree_is_named_after_its_repository(repo: Path) -> None:
    _git("commit", "-q", "--allow-empty", "-m", "one", cwd=repo)
    worktree = repo.parent / "trees/feature"
    _git("worktree", "add", "-q", str(worktree), cwd=repo)

    entries = CheckoutEntry.naming([Checkout(repo), Checkout(worktree)])

    assert [entry.label for entry in entries] == ["repo", "repo · feature"]


def test_two_folders_of_one_name_show_their_parents(tmp_path: Path) -> None:
    roots = [tmp_path / "a/app", tmp_path / "b/app"]

    entries = CheckoutEntry.naming(Checkout(root) for root in roots)

    assert [entry.label for entry in entries] == ["a/app", "b/app"]


def test_back_and_forward_skip_a_deleted_file(
    browser: RepositoryBrowser, repo: Path
) -> None:
    for path in ("docs/README.md", "src/main.py", "docs/guide.md"):
        browser.choose(path)
    (repo / "src/main.py").unlink()
    line = "Not opened: src/main.py does not exist."

    browser.back()
    back = _elements(browser)
    browser.forward()
    forward = _elements(browser)

    assert "page:docs/README.md" in back
    assert back["refusal"]["content"] == line
    assert "page:docs/guide.md" in forward
    assert forward["refusal"]["content"] == line


def test_the_tree_has_its_filter_box(browser: RepositoryBrowser) -> None:
    assert _elements(browser)["tree"]["filter"] is True


def test_the_halves_have_a_divider(browser: RepositoryBrowser) -> None:
    halves = _elements(browser)["files"]

    assert (halves["layout"], halves["split_ratio"]) == ("columns", 0.28)


def _luminance(channels: tuple[float, ...]) -> float:
    linear = [
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        for c in channels[:3]
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


@pytest.mark.parametrize("palette", [Palette.dark(), Palette.light()])
def test_the_refusal_line_reads_on_every_frame_background(palette: Palette) -> None:
    frame = BrowserFrame(
        scene_id="s",
        nodes=(),
        selected="",
        listing_problem="",
        path="",
        refusal="Not opened.",
        page=TextElement(id="page", content=""),
        can_back=False,
        can_forward=False,
    )
    pending, colors = frame.elements(), []
    while pending:
        element = pending.pop()
        pending.extend(cast("list[dict[str, object]]", element.get("children", [])))
        if element.get("content") == "Not opened.":
            colors.append(str(element["color"]))
    [color] = colors
    ink = _luminance(tuple(int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)))
    for background in (palette.frame, palette.floating):
        low, high = sorted((ink, _luminance(background.as_tuple())))
        assert (high + 0.05) / (low + 0.05) >= 4.0


def test_the_path_above_the_page_is_elided() -> None:
    frame = BrowserFrame(
        scene_id="s",
        nodes=(),
        selected="",
        listing_problem="",
        path="a/b.py",
        refusal="",
        page=TextElement(id="page", content=""),
        can_back=False,
        can_forward=False,
    )
    assert '"elide": true' in json.dumps(frame.elements())


@pytest.mark.parametrize(
    "href", ["mailto:team@example.com", "tel:+15550100", "vscode://open?a=../.."]
)
def test_a_link_files_cannot_open_says_so_and_stays(
    browser: RepositoryBrowser, href: str
) -> None:
    browser.choose("docs/guide.md")

    browser.follow("docs/guide.md", href)

    elements = _elements(browser)
    assert "page:docs/guide.md" in elements
    assert elements["refusal"]["content"] == (
        "Not opened: Files does not open that kind of link."
    )
    assert elements["back"]["disabled"] is True


def test_a_file_url_keeps_its_own_refusal(browser: RepositoryBrowser) -> None:
    browser.follow("docs/guide.md", "file:///etc/passwd")

    assert "outside this repository" in str(_elements(browser)["refusal"]["content"])


def test_a_name_that_reads_like_a_scheme_still_opens(
    browser: RepositoryBrowser, repo: Path
) -> None:
    (repo / "docs/a:b.md").write_text("# A\n")

    browser.follow("docs/guide.md", "a:b.md")

    assert "page:docs/a:b.md" in _elements(browser)


@pytest.fixture
def unreadable(repo: Path) -> Iterator[Path]:
    """Take every permission from the repository folder, then give them back."""
    mode = repo.stat().st_mode
    repo.chmod(0)
    try:
        yield repo
    finally:
        repo.chmod(mode)


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a chmod 0 folder")
@pytest.mark.parametrize(
    "act",
    [
        methodcaller("choose", "docs/guide.md"),
        methodcaller("follow", "docs/guide.md", "README.md"),
        methodcaller("follow", "docs/guide.md", "mailto:a@example.com"),
        methodcaller("open"),
    ],
    ids=["choose", "follow", "follow-address", "open"],
)
def test_an_unreadable_repository_says_so_instead_of_raising(
    browser: RepositoryBrowser,
    request: pytest.FixtureRequest,
    act: Callable[[RepositoryBrowser], object],
) -> None:
    request.getfixturevalue("unreadable")

    act(browser)

    shown = json.dumps(browser.request().elements)
    assert "Cannot list files: the folder cannot be read." in shown


@pytest.mark.parametrize(
    "act",
    [
        methodcaller("choose", "docs/guide.md"),
        methodcaller("follow", "docs/guide.md", "README.md"),
        methodcaller("open"),
    ],
    ids=["choose", "follow", "open"],
)
def test_a_repository_that_has_gone_still_says_why(
    browser: RepositoryBrowser,
    repo: Path,
    act: Callable[[RepositoryBrowser], object],
) -> None:
    repo.rename(repo.with_name("moved"))

    act(browser)

    shown = json.dumps(browser.request().elements)
    assert "Cannot list files: not a git repository." in shown


@pytest.mark.parametrize("href", ["README.md:12", "README.md:12#usage", "a.py%3A3"])
def test_a_link_to_a_line_of_a_file_names_what_was_linked(
    browser: RepositoryBrowser, repo: Path, href: str
) -> None:
    (repo / "docs/a.py").write_text("print()\n")
    browser.choose("docs/guide.md")

    browser.follow("docs/guide.md", href)

    elements = _elements(browser)
    assert "page:docs/guide.md" in elements
    named = unquote(href.partition("#")[0])
    assert elements["refusal"]["content"] == f"Not opened: docs/{named} does not exist."


@pytest.mark.parametrize("href", ["peek:1", "out:1", "docs:1", "absent.md:1"])
def test_a_colon_link_to_nothing_visible_reveals_nothing(
    browser: RepositoryBrowser, repo: Path, href: str
) -> None:
    (repo / "docs/.env").write_text("x\n")
    (repo / "docs/peek").symlink_to(".env")
    (repo.parent / "secret").write_text("x\n")
    (repo / "docs/out").symlink_to(repo.parent / "secret")
    (repo / "docs/docs").mkdir()

    browser.follow("docs/guide.md", href)

    assert _elements(browser)["refusal"]["content"] == (
        "Not opened: Files does not open that kind of link."
    )


@_needs_any_name
def test_a_link_to_a_name_that_cannot_be_sent_is_refused(
    browser: RepositoryBrowser, repo: Path
) -> None:
    (repo / os.fsdecode(b"bad\xff.md")).write_text("x")
    (repo / "ok.md").symlink_to(os.fsdecode(b"bad\xff.md"))
    browser.follow("", "ok.md")
    assert _elements(browser)["refusal"]["content"] == (
        "Not opened: its name is not UTF-8."
    )


@_needs_any_name
def test_a_refused_unsendable_name_leaves_no_history(
    browser: RepositoryBrowser, repo: Path
) -> None:
    (repo / os.fsdecode(b"bad\xff.md")).write_text("x")
    (repo / "ok.md").symlink_to(os.fsdecode(b"bad\xff.md"))
    browser.follow("", "ok.md")
    assert browser.place().history.paths == ()
