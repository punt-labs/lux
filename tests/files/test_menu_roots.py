"""The roots the menu lists, from the checkout list and the opened folders."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from punt_lux.kernel.checkout import Checkout
from punt_lux.kernel.enabled_checkouts import EnabledCheckouts
from punt_lux.kernel.home_paths import LuxHome
from punt_lux_files.browser_state import BrowserState
from punt_lux_files.checkout_entry import CheckoutEntry
from punt_lux_files.checkout_view import CheckoutView
from punt_lux_files.menu_roots import MenuRoots
from punt_lux_files.repository_browser import RepositoryBrowser


@pytest.fixture
def home(tmp_path: Path) -> LuxHome:
    return LuxHome(tmp_path / ".punt-labs" / "lux")


def _roots(home: LuxHome) -> MenuRoots:
    return MenuRoots(EnabledCheckouts(home), home)


def _enabled(home: LuxHome, root: Path) -> Path:
    marker = root / ".punt-labs" / "local" / "lux" / "enabled"
    marker.parent.mkdir(parents=True)
    marker.touch()
    (root / ".git").mkdir()
    home.prepare_root()
    (home.root / "checkouts.json").write_text(json.dumps([str(root)]))
    return root


def _opened(home: LuxHome, root: Path) -> Path:
    root.mkdir(exist_ok=True)
    home.prepare_root()
    BrowserState(home).save(root, CheckoutView(is_opened=True))
    return root


def test_both_sources_are_listed(home: LuxHome, tmp_path: Path) -> None:
    repo = _enabled(home, tmp_path / "repo")
    music = _opened(home, tmp_path / "music")

    entries = _roots(home).read().entries

    assert {entry.root for entry in entries.values()} == {repo, music}


def test_only_an_opened_root_is_marked(home: LuxHome, tmp_path: Path) -> None:
    repo = _enabled(home, tmp_path / "repo")
    music = _opened(home, tmp_path / "music")
    _opened(home, repo)

    listed = _roots(home).read()

    assert listed.only_opened == {RepositoryBrowser.scene_id_for(music)}


def test_a_root_being_opened_counts_already(home: LuxHome, tmp_path: Path) -> None:
    listed = _roots(home).read(frozenset({tmp_path}))

    assert listed.only_opened == {RepositoryBrowser.scene_id_for(tmp_path)}


def test_unread_opened_roots_are_not_complete(home: LuxHome) -> None:
    (home.prepare_root() / "files.json").mkdir()

    assert not _roots(home).read().is_complete


def test_read_opened_roots_are_complete(home: LuxHome) -> None:
    assert _roots(home).read().is_complete


def test_two_folders_of_one_name_get_labels_that_break_no_line(
    tmp_path: Path,
) -> None:
    roots = [tmp_path / "a\nb" / "docs", tmp_path / "c\x1b[2J" / "docs"]
    for root in roots:
        root.mkdir(parents=True)

    labels = [e.label for e in CheckoutEntry.naming(map(Checkout, roots))]

    assert labels == ["ab/docs", "c[2J/docs"]
