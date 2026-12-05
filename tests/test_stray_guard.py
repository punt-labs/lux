"""StrayGuard names a child nobody waited for and a thread nobody joined."""

from __future__ import annotations

import subprocess
import sys
import threading

import pytest

from tests.stray_guard import StrayGuard


def test_a_run_with_nothing_left_is_clean() -> None:
    StrayGuard().assert_clean()


def test_a_child_nobody_waited_for_is_named() -> None:
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert any(line.startswith(str(child.pid)) for line in StrayGuard().children())
        with pytest.raises(AssertionError, match=str(child.pid)):
            StrayGuard().assert_clean()
    finally:
        child.kill()
        child.wait()
    assert not any(str(child.pid) in line for line in StrayGuard().children())


def test_an_exited_child_nobody_waited_for_is_still_named() -> None:
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    try:
        while not any(
            line.startswith(str(child.pid)) and " Z" in line
            for line in StrayGuard().children()
        ):
            pass  # the child exits at once and stays a zombie until waited for
        with pytest.raises(AssertionError, match=str(child.pid)):
            StrayGuard().assert_clean()
    finally:
        child.wait()


def test_a_thread_nobody_joined_is_named() -> None:
    stop = threading.Event()
    thread = threading.Thread(target=stop.wait, name="stray-test-thread")
    thread.start()
    try:
        with pytest.raises(AssertionError, match="stray-test-thread"):
            StrayGuard().assert_clean()
    finally:
        stop.set()
        thread.join()
    StrayGuard().assert_clean()
