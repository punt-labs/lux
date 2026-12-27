"""The record of where a daemon listens reads back what it wrote."""

from __future__ import annotations

import tempfile
from pathlib import Path

from punt_lux.pty.held_socket import HeldSocket
from punt_lux.pty.record_fields import RecordFields
from punt_lux.terminal.daemon_claim import DaemonClaim
from punt_lux.terminal.local_endpoint import LocalEndpoint


def test_what_is_written_is_read_back() -> None:
    with tempfile.TemporaryDirectory(prefix="lux-") as directory:
        path = Path(directory) / "d.sock"
        claim = DaemonClaim(path)
        endpoint = LocalEndpoint(path)
        try:
            held = HeldSocket.holding(claim, endpoint)

            assert HeldSocket.from_record(RecordFields(held.record())) == held
        finally:
            endpoint.close()
            claim.close()
