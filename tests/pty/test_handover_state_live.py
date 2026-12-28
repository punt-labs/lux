"""Every carried row of state survives a hand-over, on the real daemon."""

from __future__ import annotations

import os
import shlex
import sys
import time
from collections.abc import Callable, Iterator

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.launcher import Launcher
from punt_lux.wire.stream.launcher_changes import LauncherAddRequest
from punt_lux.wire.stream.launcher_requests import LauncherListRequest
from punt_lux.wire.stream.session_requests import KillRequest
from punt_lux.wire.stream.theme_request import ThemeRequest
from tests.pty.handover_rig import HandoverRig, handover_rig

pytestmark = pytest.mark.integration

_LAUNCHERS = r"""
allow_runtime_launchers = true

[[launcher]]
name = "held"
command = '''echo last-words; exit 3'''

[[launcher]]
name = "during"
command = '''sleep 0.3; echo gap-words; exit 7'''

[[launcher]]
name = "after"
command = '''read line; echo "got $line"; exit 9'''

[[launcher]]
name = "scheme"
command = '''stty raw -echo; printf '\033[?996n';
 r=$(dd bs=1 count=9 2>/dev/null | tr -d '\033'); stty sane;
 echo "scheme=$r"; sleep 60'''

[[launcher]]
name = "stubborn"
command = '''trap '' HUP; echo ready; while :; do sleep 0.1; done'''

[[launcher]]
name = "stuck"
command = '''printf '\033]0;'; head -c 70000 /dev/zero | tr '\0' a; sleep 60'''

[[launcher]]
name = "unsticks"
command = '''printf '\033]0;'; head -c 70000 /dev/zero | tr '\0' a; sleep 2;
 printf '\007'; echo unstuck; sleep 60'''
"""


@pytest.fixture
def rig() -> Iterator[HandoverRig]:
    # One producer: spawning a separate sleep process for each of 400 rows
    # can consume the entire observation window on a busy machine.
    producer = """
import time
from pathlib import Path
state = Path.home() / '.punt-labs' / 'lux'
def wait(name):
    deadline = time.monotonic() + 45
    while not (state / name).exists():
        if time.monotonic() > deadline:
            raise TimeoutError(name)
        time.sleep(0.005)
for i in range(1, 401):
    if i == 101:
        wait('rehearsing')
    if i == 106:
        (state / 'rehearsal-output').touch()
    if i == 111:
        wait('adopting')
    if i == 116:
        (state / 'queued').touch()
        wait('resumed')
    print(f'n{i:04d} {0:060d}')
    time.sleep(0.004)
print('flood-done')
time.sleep(60)
"""
    flood = Launcher("flood", shlex.join([sys.executable, "-u", "-c", producer]))
    with handover_rig(_LAUNCHERS + flood.to_toml()) as running:
        yield running


def _restart(rig: HandoverRig) -> str:
    restarted = rig.command("restart")
    assert restarted.returncode == 0, restarted.stderr
    assert "--adopt" in rig.arguments()
    return restarted.stdout.strip()


def _wait(is_done: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 20
    while not is_done():
        assert time.monotonic() < deadline
        time.sleep(0.02)


def _entry(rig: HandoverRig, session: str) -> dict[str, object]:
    return next(item for item in rig.listed() if item["session"] == session)


def _gone(pid: int) -> bool:
    """Whether ``pid`` has ended and been collected: a zombie still answers."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def test_a_retried_token_starts_no_second_shell(rig: HandoverRig) -> None:
    first = rig.new("Build", token="once")

    _restart(rig)

    assert rig.new("Build", token="once") == first
    assert len(rig.listed()) == 1
    boot, number = first.rsplit(".", 1)
    assert rig.new() == f"{boot}.{int(number) + 1}"  # an id is never reused


def test_project_launcher_retains_name_and_retry_token_after_restart() -> None:
    entry = Launcher("Git", "echo project-ready; sleep 60", project="/tmp")
    with handover_rig(entry.to_toml()) as rig:
        session = rig.new(launcher=entry.key, token="project")
        rig.wait_screen(session, "project-ready")
        _restart(rig)
        assert rig.new(launcher=entry.key, token="project") == session
        assert _entry(rig, session)["launcher"] == "Git"
        assert len(rig.listed()) == 1


def test_the_daemons_theme_is_kept(rig: HandoverRig) -> None:
    rig.ask(ThemeRequest(rig.request_id(), "light"))

    _restart(rig)

    session = rig.new(launcher="scheme")
    rig.wait_screen(session, "scheme=[?997;2n")


def test_a_runtime_launcher_stays_listed(rig: HandoverRig) -> None:
    rig.ask(LauncherAddRequest(rig.request_id(), "added", "echo added-ran; sleep 60"))

    _restart(rig)

    names = rig.ask(LauncherListRequest(rig.request_id()))["launchers"]
    assert isinstance(names, list)
    assert "added" in names
    rig.wait_screen(rig.new(launcher="added"), "added-ran")


def test_exit_status_is_kept_before_during_and_after(rig: HandoverRig) -> None:
    held = rig.new(launcher="held")
    _wait(lambda: _entry(rig, held)["state"] == "held")
    screen = rig.screen(held)
    after = rig.new(launcher="after")
    during = rig.new(launcher="during")

    _restart(rig)

    assert (_entry(rig, held)["state"], _entry(rig, held)["exit_code"]) == ("held", 3)
    assert rig.screen(held) == screen
    _wait(lambda: _entry(rig, during)["state"] == "held")
    assert _entry(rig, during)["exit_code"] == 7
    rig.wait_screen(during, "gap-words")
    rig.type(after, "now\n")
    _wait(lambda: _entry(rig, after)["state"] == "held")
    assert _entry(rig, after)["exit_code"] == 9
    rig.wait_screen(after, "got now")


def _assert_flood(rows: list[str], count: int) -> None:
    # The system login shell can print a greeting before the producer starts.
    numbered = [row for row in rows if row.startswith("n0")]
    assert numbered == [f"n{i:04d} {0:060d}" for i in range(1, count + 1)]


def test_no_output_is_lost_or_repeated(rig: HandoverRig) -> None:
    # Start 10 rows during rehearsal, then 5 more after exec before adoption.
    # All 15 must fit in the PTY even if the old reader stops immediately.
    rig.replace_build("""
import sys, time
from pathlib import Path
state = Path.home() / '.punt-labs' / 'lux'
def release(start, receipt):
    (state / start).touch()
    deadline = time.monotonic() + 5
    while not (state / receipt).exists():
        if time.monotonic() > deadline:
            raise TimeoutError(receipt)
        time.sleep(0.005)
if '--rehearse' in sys.argv:
    release('rehearsing', 'rehearsal-output')
if '--adopt' in sys.argv:
    release('adopting', 'queued')
""")
    session = rig.new(launcher="flood", rows=500)
    before = rig.wait_screen(session, f"n0100 {0:060d}", rows=500)
    _assert_flood(before, 100)

    _restart(rig)

    adopted = rig.wait_screen(session, f"n0115 {0:060d}", rows=500)
    _assert_flood(adopted, 115)
    (rig.state / "resumed").touch()
    rows = rig.wait_screen(session, "flood-done", rows=500)
    _assert_flood(rows, 400)


def test_a_process_still_being_ended_is_collected(rig: HandoverRig) -> None:
    session = rig.new(launcher="stubborn")
    rig.wait_screen(session, "ready")
    pid = _entry(rig, session)["pid"]
    assert isinstance(pid, int)
    # A build whose rehearsal waits to be released, so the kill lands just
    # before the capture and the process is still being ended at ``exec``.
    marker, release = rig.build.with_name("rehearsed"), rig.build.with_name("go")
    script = rig.build.read_text().replace(
        "PtyEntryPoint.main()\n",
        "import pathlib, sys, time\n"
        "PtyEntryPoint.main()\n"
        "if '--rehearse' in sys.argv:\n"
        f"    pathlib.Path({str(marker)!r}).touch()\n"
        f"    while not pathlib.Path({str(release)!r}).exists():\n"
        "        time.sleep(0.005)\n",
    )
    rig.build.write_text(script)
    rig.hand_over_signal()
    _wait(marker.exists)

    rig.ask(KillRequest(rig.request_id(), session))
    release.touch()

    _wait(lambda: "--adopt" in rig.arguments())
    _wait(lambda: _gone(pid))
    assert rig.listed() == []


def test_a_screen_that_cannot_be_cut_refuses_after_waiting(rig: HandoverRig) -> None:
    session = rig.new(launcher="stuck")
    _wait(lambda: int(str(_entry(rig, session)["position"])) >= 70000)
    started = time.monotonic()

    refused = rig.command("restart")

    assert time.monotonic() - started >= 5
    assert refused.returncode == 1
    assert "stuck is in the middle of a very long escape sequence" in refused.stderr
    assert "--adopt" not in rig.arguments()
    assert _entry(rig, session)["state"] == "running"


def test_a_screen_that_becomes_cuttable_is_handed_over(rig: HandoverRig) -> None:
    session = rig.new(launcher="unsticks")
    _wait(lambda: int(str(_entry(rig, session)["position"])) >= 70000)

    assert _restart(rig) == "Kept 1 terminal: unsticks."
    rig.wait_screen(session, "unstuck")
