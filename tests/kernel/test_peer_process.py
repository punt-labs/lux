"""PeerProcess names the process at the other end of a local socket."""

from __future__ import annotations

import os
import socket

import pytest

from punt_lux.kernel.peer_process import PeerProcess


def test_kernel_peer_pid_names_the_process_holding_the_other_end() -> None:
    first, second = socket.socketpair()
    with first, second:
        assert PeerProcess.pid(first) == os.getpid()


def test_closed_socket_cannot_supply_a_pid() -> None:
    with socket.socket() as peer:
        peer.close()
        with pytest.raises(OSError):
            PeerProcess.pid(peer)
