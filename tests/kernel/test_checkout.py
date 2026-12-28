"""A checkout knows whether it is a linked worktree and belongs on the list."""

from __future__ import annotations

from pathlib import Path

import pytest

from punt_lux.kernel.checkout import PERSONAL, SHARED, ActivationState, Checkout


def linked(root: Path) -> Checkout:
    gitdir = root / "repo/.git/worktrees/linked"
    gitdir.mkdir(parents=True)
    (gitdir / "commondir").write_text("../..\n")
    (root / "linked").mkdir()
    (root / "linked/.git").write_text(f"gitdir: {gitdir}\n")
    return Checkout(root / "linked")


def mark(checkout: Checkout, marker: Path) -> None:
    (checkout.root / marker).parent.mkdir(parents=True, exist_ok=True)
    (checkout.root / marker).touch()


@pytest.mark.parametrize(
    ("markers", "belongs"),
    [
        ((), False),
        ((SHARED / "enabled",), False),
        ((PERSONAL / "enabled",), True),
        ((SHARED / "enabled", PERSONAL / "enabled"), True),
        ((PERSONAL / "enabled", PERSONAL / "disabled"), False),
    ],
)
def test_linked_worktree_belongs_only_by_its_local_marker(
    tmp_path: Path, markers: tuple[Path, ...], belongs: bool
) -> None:
    checkout = linked(tmp_path)
    for marker in markers:
        mark(checkout, marker)
    assert checkout.is_linked_worktree
    assert checkout.belongs_on_list is belongs


def test_a_submodule_is_not_a_linked_worktree(tmp_path: Path) -> None:
    (tmp_path / "super/.git/modules/sub").mkdir(parents=True)
    (tmp_path / "super/sub").mkdir()
    (tmp_path / "super/sub/.git").write_text("gitdir: ../.git/modules/sub\n")
    checkout = Checkout(tmp_path / "super/sub")
    mark(checkout, SHARED / "enabled")
    assert not checkout.is_linked_worktree
    assert checkout.belongs_on_list


def test_notes_add_to_the_notice_and_an_empty_one_does_not(tmp_path: Path) -> None:
    state = ActivationState(enabled=True, deciding_file=tmp_path)
    assert state.with_note("").notice is None
    assert state.with_note("one").with_note("two").notice == "one\ntwo"
