"""A holder that cannot clean up after a failed setup says a process was left."""

from __future__ import annotations

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.holder import PtyHolder
from punt_lux.pty.spawn_failure import ProcessLeftBehindError
from punt_lux.pty.terminal_child import TerminalChild


def test_a_failed_setup_that_cleans_up_raises_the_original_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(self: PtyHolder, _cols: int, _rows: int) -> None:
        raise OSError("resize failed")

    monkeypatch.setattr(PtyHolder, "resize", refuse)
    with pytest.raises(OSError, match="resize failed"):
        PtyHolder(argv=["/bin/sh", "-c", "exit 0"])


def test_a_failed_setup_whose_cleanup_fails_reports_the_process_left_behind(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(self: PtyHolder, _cols: int, _rows: int) -> None:
        raise OSError("resize failed")

    def hang(self: TerminalChild) -> None:
        raise TimeoutError("child did not exit")

    monkeypatch.setattr(PtyHolder, "resize", refuse)
    monkeypatch.setattr(TerminalChild, "finish", hang)
    with pytest.raises(ProcessLeftBehindError) as left:
        PtyHolder(argv=["/bin/sh", "-c", "sleep 30"])
    assert left.value.pid > 0
    assert left.value.process.pid == left.value.pid
