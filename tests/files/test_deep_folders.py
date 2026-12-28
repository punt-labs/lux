"""A repository nested deeper than the Hub's element limit still opens."""

from __future__ import annotations

from pathlib import Path

import pytest

from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.kernel.home_paths import LuxHome
from punt_lux.wire.model.elements.tree_node import TreeNode
from punt_lux.wire.model.nesting_cap import NestingCap
from punt_lux_files import BrowserState, FolderTree
from punt_lux_files.remembered_view import RememberedView
from punt_lux_files.repository_browser import RepositoryBrowser

from .conftest import Write

_BOTTOM = "/".join(["d"] * 400)
_SIXTEENTH = "/".join(["d"] * 16)


@pytest.fixture
def deep(repo: Path) -> Path:
    at = repo
    for _ in range(400):  # mkdir(parents=True) recurses, so one level at a time
        at /= "d"
        at.mkdir()
    (at / "bottom.txt").write_text("x")
    return repo


def _browser(root: Path, home: Path) -> RepositoryBrowser:
    home.mkdir(mode=0o700, exist_ok=True)
    state = BrowserState(LuxHome(home / ".punt-labs/lux"))
    found = RepositoryBrowser(root, RememberedView(state, root))
    found.open()
    return found


def _all(nodes: tuple[TreeNode, ...]) -> list[TreeNode]:
    return [node for root in nodes for _, node in root.walk("")]


def test_the_hub_accepts_the_scene_of_a_400_folder_repository(
    deep: Path, tmp_path: Path
) -> None:
    browser = _browser(deep, tmp_path / "home")
    browser.choose(f"{_BOTTOM}/bottom.txt")
    decoder = hub_element_factory(ConnectionId("t"))
    roots = [decoder.element_from_dict(e) for e in browser.request().elements]
    assert NestingCap().refusal(roots) is None


def test_below_sixteen_folders_files_are_listed_flat(deep: Path) -> None:
    leaves = [n for n in _all(FolderTree.of(deep).nodes()) if not n.children]
    assert [(n.id, n.label) for n in leaves] == [
        (f"{_BOTTOM}/bottom.txt", "d/" * 384 + "bottom.txt")
    ]


def test_only_a_path_with_a_node_is_listed(deep: Path) -> None:
    tree = FolderTree.of(deep)
    assert [tree.lists(p) for p in (_SIXTEENTH, f"{_SIXTEENTH}/d", _BOTTOM)] == [
        True,
        False,
        False,
    ]


def test_a_deep_folder_link_shows_its_readme(
    repo: Path, write: Write, tmp_path: Path
) -> None:
    folder = "/".join(["d"] * 20)
    write(f"{folder}/README.md", "# deep")
    browser = _browser(repo, tmp_path / "home")
    browser.follow("", folder)
    assert browser.place().selected == f"{folder}/README.md"


def test_a_deep_folder_without_a_readme_selects_no_missing_node(
    deep: Path, tmp_path: Path
) -> None:
    browser = _browser(deep, tmp_path / "home")
    browser.follow("", _BOTTOM)
    decoder = hub_element_factory(ConnectionId("t"))
    assert [decoder.element_from_dict(e) for e in browser.request().elements]


def test_an_empty_folder_below_the_limit_keeps_its_slash(
    repo: Path, write: Write
) -> None:
    folder = "/".join(["d"] * 16)
    write(f"{folder}/a.txt", "x")
    (repo / folder / "link").symlink_to(".")
    labels = [n.label for n in _all(FolderTree.of(repo).nodes())]
    assert labels[-2:] == ["a.txt", "link/"]
