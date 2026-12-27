"""Tests for StackRegistry: finding and stopping stacks from any checkout."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from tools.demo_stack.arguments import StackArguments
from tools.demo_stack.cli import StackCli
from tools.demo_stack.errors import StackError
from tools.demo_stack.launcher import StackLauncher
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
def test_stop_never_signals_a_reused_pid_and_counts_it_as_exited(
    registry: StackRegistry,
    parent: Path,
    sleepers: list[subprocess.Popen[bytes]],
) -> None:
    root = _stack_root(parent)
    stranger = _sleeper(sleepers)
    real = StackProcess.of(stranger.pid).to_json()
    forged = StackProcess.from_json({**real, "start": int(str(real["start"])) + 1})
    StackState(root, ":9", 1).with_process("hub", forged).save(root / ROOT_STATE_NAME)
    report = registry.stop(root)
    assert f"hub (pid {stranger.pid}): already exited (pid reused)" in report
    assert stranger.poll() is None
    assert not root.exists()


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


OLDER = "started by an older demo-stack, or start crashed before its first save"


def _legacy_sleeper(
    started: list[subprocess.Popen[bytes]], root: Path
) -> subprocess.Popen[bytes]:
    """Start a process the way a stack without state.json started its Hub."""
    env = {**os.environ, "HOME": str(root / "home")}
    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        env=env,
        start_new_session=True,
    )
    started.append(proc)
    return proc


def _wait_until_listed(registry: StackRegistry, pid: int) -> str:
    for _ in range(100):
        listing = "\n".join(registry.listing())
        if f"pid {pid}" in listing:
            return listing
        time.sleep(0.05)
    return "\n".join(registry.listing())


@needs_proc
def test_a_root_without_state_is_listed_with_the_processes_that_use_it(
    registry: StackRegistry,
    parent: Path,
    sleepers: list[subprocess.Popen[bytes]],
) -> None:
    root = _stack_root(parent)
    proc = _legacy_sleeper(sleepers, root)
    listing = _wait_until_listed(registry, proc.pid)
    assert OLDER in listing
    assert f"pid {proc.pid}: alive" in listing


@needs_proc
def test_stop_finds_a_stack_without_state_by_its_environment(
    registry: StackRegistry,
    parent: Path,
    sleepers: list[subprocess.Popen[bytes]],
) -> None:
    root = _stack_root(parent)
    proc = _legacy_sleeper(sleepers, root)
    _wait_until_listed(registry, proc.pid)
    report = registry.stop(root)
    proc.wait(timeout=10)
    assert not root.exists()
    assert any(f"pid {proc.pid}: stopped" in line for line in report)


@needs_proc
def test_stop_finds_an_xvfb_without_state_by_its_working_directory(
    registry: StackRegistry,
    parent: Path,
    tmp_path: Path,
    sleepers: list[subprocess.Popen[bytes]],
) -> None:
    root = _stack_root(parent)
    xvfb = tmp_path / "Xvfb"
    xvfb.symlink_to(sys.executable)
    proc = subprocess.Popen(
        [str(xvfb), "-c", "import time; time.sleep(60)"],
        cwd=root,
        start_new_session=True,
    )
    sleepers.append(proc)
    _wait_until_listed(registry, proc.pid)
    registry.stop(root)
    proc.wait(timeout=10)
    assert not root.exists()


@needs_proc
def test_stop_leaves_a_process_that_merely_mentions_the_root(
    registry: StackRegistry,
    parent: Path,
    sleepers: list[subprocess.Popen[bytes]],
) -> None:
    root = _stack_root(parent)
    bystander = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)", str(root)],
        start_new_session=True,
    )
    sleepers.append(bystander)
    registry.stop(root)
    assert bystander.poll() is None
    assert not root.exists()


@needs_proc
def test_stop_removes_a_root_with_no_state_and_no_process(
    registry: StackRegistry, parent: Path
) -> None:
    root = _stack_root(parent)
    registry.stop(root)
    assert not root.exists()


@needs_proc
def test_stop_all_stops_stacks_with_and_without_state(
    registry: StackRegistry,
    parent: Path,
    sleepers: list[subprocess.Popen[bytes]],
) -> None:
    recorded = _stack_root(parent, "aaaa")
    proc = _sleeper(sleepers)
    _record(recorded, proc)
    bare = _stack_root(parent, "bbbb")
    legacy = _legacy_sleeper(sleepers, bare)
    _wait_until_listed(registry, legacy.pid)
    registry.stop_all()
    proc.wait(timeout=10)
    legacy.wait(timeout=10)
    assert list(parent.iterdir()) == []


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


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
def test_an_unreadable_state_never_aborts_list_or_stop_all(
    registry: StackRegistry, parent: Path
) -> None:
    broken = _stack_root(parent, "aaaa")
    StackState(broken).save(broken / ROOT_STATE_NAME)
    (broken / ROOT_STATE_NAME).chmod(0)
    good = _stack_root(parent, "bbbb")
    StackState(good).save(good / ROOT_STATE_NAME)
    listing = "\n".join(registry.listing())
    assert str(broken) in listing
    assert str(good) in listing
    with pytest.raises(StackError, match="aaaa"):
        registry.stop_all()
    assert not good.exists()
    assert broken.is_dir()


def test_stop_all_with_no_stacks_reports_nothing_to_stop(
    registry: StackRegistry,
) -> None:
    assert registry.stop_all() == []


def test_cli_stop_all_with_no_stacks_says_so(
    parent: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = StackCli.main(["--state", str(tmp_path / "s.json"), "stop", "--all"], parent)
    assert code == 0
    assert capsys.readouterr().out == "no demo stacks\n"


def test_cli_stop_succeeds_with_a_warning_when_the_checkout_record_is_unreadable(
    parent: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _stack_root(parent)
    StackState(root).save(root / ROOT_STATE_NAME)
    bad = tmp_path / "s.json"
    bad.write_text("not json")
    code = StackCli.main(["--state", str(bad), "stop", "--root", str(root)], parent)
    captured = capsys.readouterr()
    assert code == 0
    assert captured.out.endswith("demo stack stopped\n")
    assert "warning" in captured.err
    assert not root.exists()


def test_cli_stop_forgets_the_checkout_record_of_the_stopped_stack(
    parent: Path, tmp_path: Path
) -> None:
    root = _stack_root(parent)
    state = StackState(root)
    state.save(root / ROOT_STATE_NAME)
    record = tmp_path / "s.json"
    state.save(record)
    assert (
        StackCli.main(["--state", str(record), "stop", "--root", str(root)], parent)
        == 0
    )
    assert not record.exists()


def test_status_says_when_the_recorded_stack_is_gone(
    parent: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    record = tmp_path / "s.json"
    StackState(parent / f"{ROOT_PREFIX}gone").save(record)
    code = StackCli.main(["--state", str(record), "status"], parent)
    assert code == 1
    assert "stack gone; run stop to clear the record" in capsys.readouterr().err


def test_start_forgets_a_record_whose_root_no_longer_exists(
    monkeypatch: pytest.MonkeyPatch, parent: Path, tmp_path: Path
) -> None:
    record = tmp_path / "s.json"
    StackState(parent / f"{ROOT_PREFIX}gone").save(record)
    monkeypatch.setattr(sys, "platform", "linux")
    launcher = StackLauncher(record, root_parent=parent)

    def halt(_self: StackLauncher) -> None:
        msg = "halted after the stale-record check"
        raise StackError(msg)

    monkeypatch.setattr(StackLauncher, "_launch", halt)
    with pytest.raises(StackError, match="halted after"):
        launcher.start()


@needs_proc
def test_start_still_refuses_a_record_whose_root_exists(
    parent: Path, tmp_path: Path
) -> None:
    root = _stack_root(parent)
    record = tmp_path / "s.json"
    StackState(root).save(record)
    with pytest.raises(StackError, match="already recorded"):
        StackLauncher(record, root_parent=parent).start()


def test_a_root_deleted_mid_scan_is_reported_and_the_rest_listed(
    monkeypatch: pytest.MonkeyPatch, registry: StackRegistry, parent: Path
) -> None:
    vanishing = _stack_root(parent, "aaaa")
    kept = _stack_root(parent, "bbbb")
    StackState(kept).save(kept / ROOT_STATE_NAME)
    real = StackRegistry.roots

    def roots_then_delete(self: StackRegistry) -> list[Path]:
        found = real(self)
        shutil.rmtree(vanishing)
        return found

    monkeypatch.setattr(StackRegistry, "roots", roots_then_delete)
    listing = "\n".join(registry.listing())
    assert f"{vanishing}  cannot be read" in listing
    assert str(kept) in listing


def _launched_program(tmp_path: Path, name: str) -> Path:
    """Return a path named ``name`` that runs Python, as a launched binary would."""
    link = tmp_path / name
    link.symlink_to(sys.executable)
    return link


@needs_proc
def test_stop_finds_a_stack_without_state_by_its_working_directory(
    registry: StackRegistry,
    parent: Path,
    tmp_path: Path,
    sleepers: list[subprocess.Popen[bytes]],
) -> None:
    """A real Hub rewrites its process title, which erases HOME from environ."""
    root = _stack_root(parent)
    clean = {k: v for k, v in os.environ.items() if str(root) not in v}
    proc = subprocess.Popen(
        [
            str(_launched_program(tmp_path, "luxd-hub")),
            "-c",
            "import time; time.sleep(60)",
        ],
        cwd=root,
        env=clean,
        start_new_session=True,
    )
    sleepers.append(proc)
    assert f"pid {proc.pid}" in _wait_until_listed(registry, proc.pid)
    registry.stop(root)
    proc.wait(timeout=10)
    assert not root.exists()


@needs_proc
def test_a_process_sitting_in_the_root_that_the_stack_did_not_launch_survives(
    registry: StackRegistry,
    parent: Path,
    sleepers: list[subprocess.Popen[bytes]],
) -> None:
    root = _stack_root(parent)
    clean = {k: v for k, v in os.environ.items() if str(root) not in v}
    reader = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        cwd=root,
        env=clean,
        start_new_session=True,
    )
    sleepers.append(reader)
    time.sleep(0.3)
    assert "no live process" in "\n".join(registry.listing())
    registry.stop_all()
    assert reader.poll() is None
    assert not root.exists()


@needs_proc
def test_stop_run_from_inside_the_root_spares_its_own_ancestors(
    parent: Path, tmp_path: Path, sleepers: list[subprocess.Popen[bytes]]
) -> None:
    root = _stack_root(parent)
    repo = Path(__file__).resolve().parents[2]
    stop = (
        "from pathlib import Path\n"
        "from tools.demo_stack.registry import StackRegistry\n"
        f"StackRegistry(Path({str(parent)!r})).stop(Path({str(root)!r}))\n"
    )
    wrapper = (
        "import subprocess, sys\n"
        f"sys.exit(subprocess.run([sys.executable, '-c', {stop!r}]).returncode)\n"
    )
    shell = subprocess.Popen(
        [str(_launched_program(tmp_path, "luxd-display")), "-c", wrapper],
        cwd=root,
        env={**os.environ, "PYTHONPATH": str(repo)},
        start_new_session=True,
    )
    sleepers.append(shell)
    assert shell.wait(timeout=30) == 0
    assert not root.exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
def test_cli_stop_all_succeeds_with_a_warning_when_the_record_cannot_be_read(
    parent: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _stack_root(parent)
    StackState(root).save(root / ROOT_STATE_NAME)
    record = tmp_path / "s.json"
    StackState(root).save(record)
    record.chmod(0)
    code = StackCli.main(["--state", str(record), "stop", "--all"], parent)
    captured = capsys.readouterr()
    assert code == 0
    assert "warning" in captured.err
    assert not root.exists()
