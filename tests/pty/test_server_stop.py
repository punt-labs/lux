"""A stop requested while the daemon is mid-tick is never lost."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from punt_lux.pty.peer_book import PeerBook
from punt_lux.pty.server import PtyServer

if TYPE_CHECKING:
    import pytest


def test_a_stop_that_lands_during_the_idle_check_ends_the_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SIGTERM's handler runs between bytecodes, so it can land inside a tick."""
    with tempfile.TemporaryDirectory(prefix="lxstop-", dir="/tmp") as directory:
        server = PtyServer(Path(directory) / "pty.sock", idle_timeout=None)

        def expired_while_signalled(_book: PeerBook, _sessions: int) -> bool:
            server.stop()  # what the SIGTERM handler does
            return False  # the daemon is not idle

        monkeypatch.setattr(PeerBook, "expired", expired_while_signalled)
        try:
            assert not server.tick()
        finally:
            server.close()
