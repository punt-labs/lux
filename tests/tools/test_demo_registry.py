"""Tests for StackRegistry: finding and stopping stacks from any checkout."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from tools.demo_stack.arguments import StackArguments
from tools.demo_stack.errors import StackError
from tools.demo_stack.process import StackProcess
from tools.demo_stack.registry import StackRegistry
from tools.demo_stack.state import ROOT_PREFIX, ROOT_STATE_NAME, StackState

needs_proc = pytest.mark.skipif(
    sys.platform != "linux", reason="the demo stack identifies children through /proc"
)
BORN = 1_000_000.0


@pytest.fixture
def parent(tmp_path: Path) -> Path:
    """A stand-in for /tmp that holds only this test's stacks."""
    made = tmp_path / "fake-tmp"
    made.mkdir()
    return made


@pytest.fixture
def registry(parent: Path) -> StackRegistry:
    return StackRegistry(parent, clock=lambda: BORN + 26 * 3600)


@pytest.fixture
def sleepers() -> Iterator[list[subprocess.Popen[bytes]]]:
    started: list[subprocess.Popen[bytes]] = []
    yield started
    for proc in started:
        proc.kill()
        proc.wait()


def _sleeper(started: list[subprocess.Popen[bytes]]) -> subprocess.Popen[bytes]:
    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        start_new_session=True,
    )
    started.append(proc)
    return proc


def _stack_root(parent: Path, name: str = "aaaa") -> Path:
    root = parent / f"{ROOT_PREFIX}{name}"
    (root / "home").mkdir(parents=True)
    return root


def _record(root: Path, proc: subprocess.Popen[bytes]) -> None:
    state = StackState(root, ":9", 4321).with_process("hub", StackProcess.of(proc.pid))
    state.save(root / ROOT_STATE_NAME)
    os.utime(root, (BORN, BORN))


@needs_proc
def test_a_stack_unreachable_from_any_checkout_is_listed(
    registry: StackRegistry,
    parent: Path,
    sleepers: list[subprocess.Popen[bytes]],
) -> None:
    root = _stack_root(parent)
    proc = _sleeper(sleepers)
    _record(root, proc)
    listing = "\n".join(registry.listing())
    assert str(root) in listing
    assert "http://127.0.0.1:4321" in listing
    assert f"hub (pid {proc.pid}): alive" in listing
    assert "age 1d2h" in listing


@needs_proc
def test_stop_kills_the_recorded_pid_and_removes_the_root(
    registry: StackRegistry,
    parent: Path,
    sleepers: list[subprocess.Popen[bytes]],
) -> None:
    root = _stack_root(parent)
    proc = _sleeper(sleepers)
    _record(root, proc)
    report = registry.stop(root)
    proc.wait(timeout=10)
    assert not root.exists()
    assert any("stopped" in line for line in report)


@needs_proc
def test_a_root_with_no_live_process_is_reported_and_left_alone(
    registry: StackRegistry,
    parent: Path,
    sleepers: list[subprocess.Popen[bytes]],
) -> None:
    root = _stack_root(parent)
    proc = _sleeper(sleepers)
    _record(root, proc)
    proc.kill()
    proc.wait()
    assert "no live process" in "\n".join(registry.listing())
    assert root.is_dir()


@needs_proc
def test_stop_all_stops_every_stack(
    registry: StackRegistry,
    parent: Path,
    sleepers: list[subprocess.Popen[bytes]],
) -> None:
    procs: list[subprocess.Popen[bytes]] = []
    for name in ("aaaa", "bbbb"):
        proc = _sleeper(sleepers)
        _record(_stack_root(parent, name), proc)
        procs.append(proc)
    registry.stop_all()
    for proc in procs:
        proc.wait(timeout=10)
    assert list(parent.iterdir()) == []


@needs_proc
def test_stop_never_kills_a_reused_pid(
    registry: StackRegistry,
    parent: Path,
    sleepers: list[subprocess.Popen[bytes]],
) -> None:
    root = _stack_root(parent)
    stranger = _sleeper(sleepers)
    real = StackProcess.of(stranger.pid).to_json()
    forged = StackProcess.from_json({**real, "start": int(str(real["start"])) + 1})
    StackState(root, ":9", 1).with_process("hub", forged).save(root / ROOT_STATE_NAME)
    with pytest.raises(StackError, match="skipped"):
        registry.stop(root)
    assert stranger.poll() is None
    assert root.is_dir()


def test_stop_refuses_a_directory_outside_the_parent(
    registry: StackRegistry, tmp_path: Path
) -> None:
    precious = tmp_path / f"{ROOT_PREFIX}precious"
    precious.mkdir()
    StackState(precious).save(precious / ROOT_STATE_NAME)
    with pytest.raises(StackError, match="not a demo stack root"):
        registry.stop(precious)
    assert precious.is_dir()


def test_stop_refuses_a_state_that_names_another_root(
    registry: StackRegistry, parent: Path
) -> None:
    mine = _stack_root(parent, "aaaa")
    other = _stack_root(parent, "bbbb")
    StackState(other).save(mine / ROOT_STATE_NAME)
    with pytest.raises(StackError, match="names a different root"):
        registry.stop(mine)
    assert other.is_dir()


def test_a_root_without_state_is_listed_and_survives_stop_all(
    registry: StackRegistry, parent: Path
) -> None:
    root = _stack_root(parent)
    assert "no state.json" in "\n".join(registry.listing())
    with pytest.raises(StackError, match=r"no state\.json"):
        registry.stop_all()
    assert root.is_dir()


def test_an_empty_parent_lists_nothing(registry: StackRegistry) -> None:
    assert registry.listing() == ["no demo stacks"]


def test_stop_takes_a_root_or_all_but_not_both(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert StackArguments.parse(["stop", "--all"]).all is True
    assert StackArguments.parse(["stop", "--root", "/x"]).root == Path("/x")
    with pytest.raises(SystemExit):
        StackArguments.parse(["stop", "--all", "--root", "/x"])
    assert "not allowed with" in capsys.readouterr().err
