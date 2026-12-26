"""SaveOnStop: a layout still waiting when the Display is stopped is written."""

from __future__ import annotations

import json
import signal
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from punt_lux.display.settings.save_on_stop import SaveOnStop

# Hold a change, then block in a native call, as the render loop does.
_CHILD = """
import signal, sys, time
from pathlib import Path
from punt_lux.display.settings.rooms_content import RoomsContent
from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.display.settings.save_on_stop import SaveOnStop
from punt_lux.display.settings.saved_rooms import SavedRooms
from punt_lux.display.tiling.layout_snapshot import LayoutSnapshot

for number in (signal.SIGTERM, signal.SIGHUP):
    signal.signal(number, signal.SIG_DFL)
saved = SavedRooms(guard=SaveOnStop())
saved.open(RoomsFile(Path(sys.argv[1])), lambda *_: None)
saved.hold(RoomsContent(LayoutSnapshot(3, (), ())))
if sys.argv[2] == "written":
    saved.save_owed()
print("ready", flush=True)
time.sleep(30)
"""


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGHUP])
@pytest.mark.parametrize("state", ["waiting", "written"])
def test_a_stop_signal_still_ends_the_process_with_the_layout_written(
    tmp_path: Path, number: signal.Signals, state: str
) -> None:
    path = tmp_path / "rooms.json"
    with subprocess.Popen(
        [sys.executable, "-c", _CHILD, str(path), state],
        stdout=subprocess.PIPE,
        text=True,
    ) as child:
        assert child.stdout is not None
        assert child.stdout.readline() == "ready\n"
        child.send_signal(number)
        returncode = child.wait(timeout=10)

    assert (returncode, json.loads(path.read_text())["current"]) == (-number, 3)


def test_nothing_is_left_watching_once_the_save_is_done() -> None:
    before = threading.active_count(), signal.getsignal(signal.SIGTERM)
    guard = SaveOnStop()
    guard.arm(lambda: None)
    guard.disarm()

    assert (threading.active_count(), signal.getsignal(signal.SIGTERM)) == before


_HUNG_SAVE = """
import signal, time
from punt_lux.display.settings.save_on_stop import SaveOnStop

signal.signal(signal.SIGTERM, signal.SIG_DFL)
guard = SaveOnStop()
guard.arm(lambda: time.sleep(30))
print("ready", flush=True)
time.sleep(30)
"""


def test_one_signal_ends_the_process_when_the_save_hangs() -> None:
    with subprocess.Popen(
        [sys.executable, "-c", _HUNG_SAVE], stdout=subprocess.PIPE, text=True
    ) as child:
        try:
            assert child.stdout is not None
            assert child.stdout.readline() == "ready\n"
            child.send_signal(signal.SIGTERM)
            returncode = child.wait(timeout=8)
        finally:
            child.kill()

    assert returncode == -signal.SIGTERM
