"""Argument lists decode from both kernels' formats, and unreadable ones are none."""

from __future__ import annotations

import os
import struct
import sys

import pytest

from punt_lux.pty.process_arguments import ProcessArguments


def test_a_linux_command_line_splits_on_nul() -> None:
    data = b"python3\0-m\0pytest\0"
    assert ProcessArguments.from_cmdline(data) == ("python3", "-m", "pytest")


def test_a_macos_argument_block_skips_the_path_and_stops_at_the_count() -> None:
    data = struct.pack("i", 2) + b"/usr/bin/python3\0\0\0python3\0a.py\0HOME=/x\0"
    assert ProcessArguments.from_procargs2(data) == ("python3", "a.py")


def test_a_short_macos_block_is_no_arguments() -> None:
    assert ProcessArguments.from_procargs2(b"\1") == ()


@pytest.mark.skipif(sys.platform != "linux", reason="reads /proc")
def test_this_process_reads_its_own_arguments() -> None:
    assert ProcessArguments.of(os.getpid())


def test_a_process_that_is_not_there_has_no_arguments() -> None:
    assert ProcessArguments.of(2**22 + 1) == ()
