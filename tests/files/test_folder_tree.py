"""The tree lists what git would show, and says why when it cannot."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

from punt_lux.wire.model.elements.tree_node import TreeNode
from punt_lux_files import FolderTree

from .conftest import GIT, Write

_ROOT = Path(__file__).resolve().parents[2]
_MISSING = "Cannot list files: git is not installed."
_OWNER = "Cannot list files: git does not trust this folder's owner."
_FAILED = "Cannot list files: git failed. Run git status there to see why."


def _ids(nodes: tuple[TreeNode, ...]) -> Iterator[str]:
    for node in nodes:
        yield from node.ids()


def test_lists_this_repository_without_ignored_or_hidden_files() -> None:
    listed = set(_ids(FolderTree.of(_ROOT).nodes()))
    assert {"README.md", "tests", "tests/files/test_folder_tree.py"} <= listed
    assert not any(part.startswith(".") for i in listed for part in i.split("/"))
    assert not any("__pycache__" in i for i in listed)


def test_folders_come_first_then_files_by_name(repo: Path, write: Write) -> None:
    for name in ("b.txt", "A.txt", "z/one.py", "c/two.py"):
        write(name, "x")
    assert [n.id for n in FolderTree.of(repo).nodes()] == ["c", "z", "A.txt", "b.txt"]


def test_ignored_and_hidden_names_are_left_out(repo: Path, write: Write) -> None:
    write(".gitignore", "build/\n")
    write("build/out.bin", "x")
    write(".env", "x")
    write("docs/.notes/a.md", "x")
    write("docs/a.md", "x")
    assert set(_ids(FolderTree.of(repo).nodes())) == {"docs", "docs/a.md"}


def test_a_named_folder_is_open(repo: Path, write: Write) -> None:
    write("docs/api/a.md", "x")
    (docs,) = FolderTree.of(repo).nodes(open_folders=frozenset({"docs"}))
    assert (docs.open, docs.children[0].open) == (True, False)


def test_a_nested_repository_has_nothing_under_it(repo: Path, write: Write) -> None:
    write("vendor/lib/a.py", "x")
    subprocess.run([GIT, "init", "-q", str(repo / "vendor/lib")], check=True)
    (vendor,) = FolderTree.of(repo).nodes()
    assert [(n.label, n.children) for n in vendor.children] == [("lib/", ())]


def test_a_folder_without_git_says_so(tmp_path: Path) -> None:
    tree = FolderTree.of(tmp_path)
    assert tree.problem == "Cannot list files: not a git repository."
    assert tree.nodes() == ()


def test_missing_git_is_named(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    assert FolderTree.of(repo).problem == _MISSING


def test_an_untrusted_owner_is_named(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GIT_TEST_ASSUME_DIFFERENT_OWNER", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")
    assert FolderTree.of(repo).problem == _OWNER


def test_any_other_failure_says_where_to_look(tmp_path: Path) -> None:
    (tmp_path / ".git").write_text("gitdir: /nowhere\n")
    assert FolderTree.of(tmp_path).problem == _FAILED


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every folder")
def test_an_unreadable_folder_is_reported(repo: Path, write: Write) -> None:
    write("a.txt", "x")
    write("locked/b.txt", "x")
    (repo / "locked").chmod(0)
    try:
        tree = FolderTree.of(repo)
    finally:
        (repo / "locked").chmod(0o700)
    assert tree.problem == "Some folders could not be listed."
    assert "a.txt" in set(_ids(tree.nodes()))


def test_the_repository_cannot_make_git_run_a_program(
    repo: Path, write: Write, tmp_path: Path
) -> None:
    ran = tmp_path / "ran"
    touch = shutil.which("touch")
    hook = write("hook.sh", f"#!/bin/sh\n{touch} {ran}\n")
    hook.chmod(0o755)
    subprocess.run(
        [GIT, "-C", str(repo), "config", "core.fsmonitor", str(hook)], check=True
    )
    FolderTree.of(repo)
    assert not ran.exists()


def test_labels_drop_line_breaks_and_direction_marks(repo: Path, write: Write) -> None:
    write("a\u202eb\nc.txt", "x")
    (node,) = FolderTree.of(repo).nodes()
    assert node.label == "abc.txt"


def test_the_readme_of_a_folder(repo: Path, write: Write) -> None:
    write("docs/README.md", "x")
    write("src/a.py", "x")
    tree = FolderTree.of(repo)
    assert (tree.readme("docs"), tree.readme("src"), tree.readme("")) == (
        "docs/README.md",
        "",
        "",
    )


def test_a_link_to_a_folder_inside_is_a_folder_with_nothing_under_it(
    repo: Path, write: Write
) -> None:
    write("docs/a.md", "x")
    write("b.txt", "x")
    (repo / "latest").symlink_to("docs")
    nodes = FolderTree.of(repo).nodes()
    assert [(n.label, len(n.children)) for n in nodes] == [
        ("docs", 1),
        ("latest/", 0),
        ("b.txt", 0),
    ]


def test_a_link_to_an_outside_folder_is_not_listed_as_one(
    repo: Path, tmp_path: Path
) -> None:
    (tmp_path / "elsewhere").mkdir()
    (repo / "out").symlink_to(tmp_path / "elsewhere")
    assert [n.label for n in FolderTree.of(repo).nodes()] == ["out"]


def _git(at: Path, *arguments: str) -> None:
    identity = ("-c", "user.name=t", "-c", "user.email=t@example.com")
    allow = ("-c", "protocol.file.allow=always", "-c", "commit.gpgsign=false")
    subprocess.run([GIT, "-C", str(at), *identity, *allow, *arguments], check=True)


@pytest.fixture
def outside(tmp_path: Path) -> Path:
    folder = tmp_path / "outside"
    folder.mkdir()
    (folder / "private.txt").write_text("x")
    return folder


def _committed(repo: Path, write: Write) -> None:
    write("inside.txt", "x")
    _git(repo, "add", "inside.txt")
    _git(repo, "commit", "-qm", "one")


def test_core_worktree_cannot_move_the_listing(
    repo: Path, write: Write, outside: Path
) -> None:
    write("inside.txt", "x")
    _git(repo, "config", "core.worktree", str(outside))
    assert set(_ids(FolderTree.of(repo).nodes())) == {"inside.txt"}


def test_a_linked_worktree_lists_itself(
    repo: Path, write: Write, outside: Path, tmp_path: Path
) -> None:
    _committed(repo, write)
    linked = tmp_path / "linked"
    _git(repo, "worktree", "add", "-q", str(linked))
    (linked / "new.txt").write_text("x")
    _git(repo, "config", "core.worktree", str(outside))
    assert set(_ids(FolderTree.of(linked).nodes())) == {"inside.txt", "new.txt"}


def test_a_submodule_checkout_lists_itself(
    repo: Path, write: Write, outside: Path, tmp_path: Path
) -> None:
    _committed(repo, write)
    parent = tmp_path / "parent"
    parent.mkdir()
    _git(parent, "init", "-q")
    _git(parent, "submodule", "add", "-q", str(repo), "sub")
    (parent / "sub/new.txt").write_text("x")
    listed = set(_ids(FolderTree.of(parent / "sub").nodes()))
    assert listed == {"inside.txt", "new.txt"}
    _git(parent / "sub", "config", "core.worktree", str(outside))
    assert set(_ids(FolderTree.of(parent / "sub").nodes())) == listed
