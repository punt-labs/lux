"""Keep demo observation confined to the private Display."""

import socket
import tempfile
from pathlib import Path

import pytest

from tools.demo_stack.errors import StackError
from tools.demo_stack.events import demo_events
from tools.demo_stack.process import StackProcess
from tools.demo_stack.state import ROOT_PARENT, ROOT_PREFIX, StackState


def test_event_observer_rejects_an_escaped_socket(tmp_path: Path) -> None:
    with tempfile.TemporaryDirectory(dir=ROOT_PARENT, prefix=ROOT_PREFIX) as root:
        state = StackState(Path(root))
        state.run_dir.symlink_to(tmp_path, target_is_directory=True)
        with pytest.raises(StackError, match="outside the demo stack"):
            demo_events(state, 1)


def test_wrong_display_receives_no_query() -> None:
    with tempfile.TemporaryDirectory(dir=ROOT_PARENT, prefix=ROOT_PREFIX) as root:
        state = StackState(Path(root)).with_process("display", StackProcess(-1, 1, ""))
        state.run_dir.mkdir()
        with socket.socket(socket.AF_UNIX) as server:
            server.settimeout(2)
            server.bind(str(state.socket))
            server.listen(1)
            with pytest.raises(StackError, match="does not belong"):
                demo_events(state, 1)
            peer, _ = server.accept()
            with peer:
                peer.settimeout(2)
                assert peer.recv(1) == b""
