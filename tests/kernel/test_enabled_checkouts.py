"""The checkout list reports only enabled folders and loses no concurrent write."""

from __future__ import annotations

import fcntl
import json
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from punt_lux.kernel import enabled_checkouts
from punt_lux.kernel.checkout import Checkout
from punt_lux.kernel.checkout_roll import CheckoutRoll
from punt_lux.kernel.enabled_checkouts import EnabledCheckouts
from punt_lux.kernel.home_paths import LuxHome

MARKER = Path(".punt-labs/local/lux/enabled")

_ADD = """
import sys
from pathlib import Path
from punt_lux.kernel.checkout import Checkout
from punt_lux.kernel.enabled_checkouts import EnabledCheckouts

print("ready", flush=True)
sys.stdin.readline()
for folder in sys.argv[1:]:
    if line := EnabledCheckouts.sync(Checkout(Path(folder))):
        raise SystemExit(line)
"""


@pytest.fixture
def listing(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> EnabledCheckouts:
    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("home")))
    return EnabledCheckouts(LuxHome.resolve())


def enabled(root: Path) -> Checkout:
    (root / MARKER).parent.mkdir(parents=True)
    (root / MARKER).touch()
    return Checkout(root.resolve())


def test_no_list_reports_nothing(listing: EnabledCheckouts) -> None:
    assert listing.current().known == ()
    assert not listing.path.exists()


def test_an_entry_without_its_marker_or_folder_is_not_reported(
    listing: EnabledCheckouts, tmp_path: Path
) -> None:
    kept, unmarked, gone = (enabled(tmp_path / name) for name in ("a", "b", "c"))
    for checkout in (kept, unmarked, gone):
        assert EnabledCheckouts.sync(checkout) == ""
    (unmarked.root / MARKER).unlink()
    shutil.rmtree(gone.root)
    assert listing.current() == CheckoutRoll(enabled=(kept,))


def test_a_checkout_that_stops_qualifying_is_removed(
    listing: EnabledCheckouts, tmp_path: Path
) -> None:
    first, second = enabled(tmp_path / "a"), enabled(tmp_path / "b")
    EnabledCheckouts.sync(first)
    EnabledCheckouts.sync(second)
    (first.root / MARKER).unlink()
    EnabledCheckouts.sync(first)
    assert json.loads(listing.path.read_text()) == [str(second.root)]
    assert list(listing.path.parent.glob(".checkouts-*")) == []


@pytest.mark.parametrize("content", ["{}", '["/a", 1]', "not json", "\udcff"])
def test_a_damaged_list_is_set_aside_once_and_starts_empty(
    listing: EnabledCheckouts, content: str, caplog: pytest.LogCaptureFixture
) -> None:
    listing.path.parent.mkdir(parents=True, mode=0o700)
    listing.path.write_bytes(content.encode(errors="surrogateescape"))

    assert listing.current() == CheckoutRoll()
    assert listing.current() == CheckoutRoll()

    (aside,) = listing.path.parent.glob("checkouts.json.damaged-*")
    assert aside.read_bytes() == content.encode(errors="surrogateescape")
    (warned,) = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert str(aside) in warned.getMessage()


def test_enable_repairs_a_damaged_list(
    listing: EnabledCheckouts, tmp_path: Path
) -> None:
    listing.path.parent.mkdir(parents=True, mode=0o700)
    listing.path.write_text("not json")
    checkout = enabled(tmp_path / "a")

    assert EnabledCheckouts.sync(checkout) == ""

    assert listing.current() == CheckoutRoll(enabled=(checkout,))


def test_a_held_lock_is_reported_instead_of_waited_on_forever(
    listing: EnabledCheckouts,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(enabled_checkouts, "_LOCK_WAIT", 0.0)
    lock = listing.path.with_name("checkouts.lock")
    lock.parent.mkdir(parents=True, mode=0o700)
    with lock.open("w") as holder:
        fcntl.flock(holder, fcntl.LOCK_EX)
        assert "has held" in EnabledCheckouts.sync(enabled(tmp_path / "secret"))
    assert not listing.path.exists()
    loud = [r.getMessage() for r in caplog.records if r.levelno > logging.DEBUG]
    assert loud
    assert "secret" not in "".join(loud)


def test_two_processes_adding_different_folders_lose_neither(
    listing: EnabledCheckouts, tmp_path: Path
) -> None:
    batches = [
        [str(enabled(tmp_path / f"{side}{index}").root) for index in range(40)]
        for side in "ab"
    ]
    writers = [
        subprocess.Popen(
            [sys.executable, "-c", _ADD, *batch],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env=os.environ.copy(),
            text=True,
        )
        for batch in batches
    ]
    for writer in writers:
        assert writer.stdout is not None
        assert writer.stdout.readline() == "ready\n"
    for writer in writers:
        assert writer.stdin is not None
        writer.stdin.write("go\n")
        writer.stdin.flush()
    assert [writer.wait(timeout=60) for writer in writers] == [0, 0]
    for writer in writers:
        writer.communicate()
    stored = json.loads(listing.path.read_text())
    assert sorted(stored) == sorted(batches[0] + batches[1])


def repository(root: Path) -> Path:
    subprocess.run(("/usr/bin/env", "git", "init", "-q", str(root)), check=True)
    return root.resolve()


def test_a_subfolder_teaches_the_checkout_that_holds_it(
    listing: EnabledCheckouts, tmp_path: Path
) -> None:
    checkout = enabled(repository(tmp_path / "a"))
    (checkout.root / "src/deep").mkdir(parents=True)

    listing.learn(str(checkout.root / "src/deep"))

    assert listing.current() == CheckoutRoll(enabled=(checkout,))


@pytest.mark.parametrize("marker", ["local/lux/disabled", "lux/opt-out", None])
def test_a_repository_whose_markers_do_not_enable_it_is_not_learned(
    listing: EnabledCheckouts, tmp_path: Path, marker: str | None
) -> None:
    root = repository(tmp_path / "a")
    if marker is not None:
        enabled(root)
        (root / ".punt-labs" / marker).parent.mkdir(parents=True, exist_ok=True)
        (root / ".punt-labs" / marker).touch()

    listing.learn(str(root))

    assert not listing.path.exists()


def test_a_missing_folder_does_not_teach_the_checkout_above_it(
    listing: EnabledCheckouts, tmp_path: Path
) -> None:
    root = enabled(repository(tmp_path / "a")).root

    listing.learn(str(root / "gone"))

    assert not listing.path.exists()


def test_a_folder_outside_any_checkout_is_not_learned(
    listing: EnabledCheckouts, tmp_path: Path
) -> None:
    listing.learn(str(enabled(tmp_path / "plain").root))

    assert not listing.path.exists()


def test_a_relative_path_is_not_learned(
    listing: EnabledCheckouts, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    enabled(repository(tmp_path / "a"))
    monkeypatch.chdir(tmp_path)

    listing.learn("a")

    assert not listing.path.exists()


@pytest.mark.parametrize("by_hand", [False, True])
def test_a_worktree_is_learned_only_once_turned_on_there(
    listing: EnabledCheckouts, tmp_path: Path, by_hand: bool
) -> None:
    main = repository(tmp_path / "main")
    author = ("-c", "user.name=a", "-c", "user.email=a@b")
    (main / ".punt-labs/lux").mkdir(parents=True)
    (main / ".punt-labs/lux/enabled").touch()
    for command in (
        ("add", "-A"),
        (*author, "commit", "-qm", "1"),
        ("worktree", "add", "-q", str(tmp_path / "side")),
    ):
        subprocess.run(("/usr/bin/env", "git", *command), cwd=main, check=True)
    side = (tmp_path / "side").resolve()
    if by_hand:
        (side / MARKER).parent.mkdir(parents=True)
        (side / MARKER).touch()

    listing.learn(str(side))

    assert listing.current().known == ((Checkout(side),) if by_hand else ())
