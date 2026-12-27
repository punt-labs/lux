"""Nothing raised while a hand-over is tried ends the daemon."""

from __future__ import annotations

import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.child import ChildLifetime
from punt_lux.pty.daemon_exchange import (
    SOCKET_ENVIRONMENT,
    TERMINAL_MARKER_ENVIRONMENT,
)
from punt_lux.pty.handover import Handover
from punt_lux.pty.installed_build import InstalledBuild
from punt_lux.pty.rehearsal import Rehearsal
from punt_lux.pty.server import PtyServer
from punt_lux.service.handover_files import HandoverOutcome
from punt_lux.service.inside_terminal import InsideTerminal


class _Server:
    """The parts of the daemon a hand-over asks for, one of which may fail."""

    terminals = ("Build",)
    inherited_descriptors: tuple[int, ...] = ()

    def __init__(self, failure: Exception | None = None) -> None:
        self._failure = failure

    def record(self) -> dict[str, object]:
        if self._failure is not None:
            raise self._failure
        return {}

    def end_finished(self) -> None:
        return None


def _candidate(tmp_path: Path, body: str) -> InstalledBuild:
    script = tmp_path / "luxd-pty"
    script.write_text(f"#!{sys.executable}\n{body}\n")
    script.chmod(0o700)
    return InstalledBuild((str(script),))


def _handover(server: _Server, build: InstalledBuild) -> Handover:
    return Handover(cast("PtyServer", server), None, build)


def _advance_until(handover: Handover, is_done: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 10
    while not is_done():
        assert time.monotonic() < deadline
        handover.advance()
        time.sleep(0.01)


def _refused() -> bool:
    return HandoverOutcome.read().result == "refused"


@pytest.fixture(autouse=True)
def _own_outcome_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))


def _open_descriptors() -> int:
    return len(list(Path("/dev/fd").iterdir()))


def test_the_names_a_restart_reads_are_the_daemons() -> None:
    assert (InsideTerminal.MARKER, InsideTerminal.SOCKET) == (
        TERMINAL_MARKER_ENVIRONMENT,
        SOCKET_ENVIRONMENT,
    )


def test_any_failure_to_capture_is_a_refusal(tmp_path: Path) -> None:
    handover = _handover(_Server(KeyError("lost")), _candidate(tmp_path, ""))
    handover.ask()

    handover.advance()

    assert _refused()
    assert "KeyError" not in HandoverOutcome.read().reason


def test_a_candidate_that_will_not_start_leaks_no_descriptor() -> None:
    handover = _handover(_Server(), InstalledBuild(("/nonexistent/luxd-pty",)))
    before = _open_descriptors()
    handover.ask()

    handover.advance()

    assert _refused()
    assert _open_descriptors() == before


def test_a_candidate_that_will_not_die_is_refused_and_collected_later(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def stubborn(self: ChildLifetime) -> None:
        raise TimeoutError(f"child {self.pid} did not exit after SIGKILL")

    monkeypatch.setattr(ChildLifetime, "kill", stubborn)
    monkeypatch.setattr(Rehearsal, "TIMEOUT_S", 0.2)
    handover = _handover(_Server(), _candidate(tmp_path, "import time; time.sleep(30)"))
    handover.ask()

    _advance_until(handover, _refused)

    assert "did not answer" in HandoverOutcome.read().reason
    # Nothing is left unreaped once later turns have run.
    _advance_until(handover, lambda: not handover.has_late_candidates)
