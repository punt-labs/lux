"""The saved browsing state survives restarts, damage and two writers."""

from __future__ import annotations

import errno
import json
import logging
import subprocess
import sys
from pathlib import Path

import pytest

from punt_lux.kernel.home_paths import LuxHome
from punt_lux_files import BrowserState, CheckoutView, History

_WRITER = """
import sys
from pathlib import Path
from punt_lux.kernel.home_paths import LuxHome
from punt_lux_files import BrowserState, CheckoutView

state = BrowserState(LuxHome(Path(sys.argv[1])))
for number in range(40):
    checkout = Path(f"/repo/{sys.argv[2]}-{number}")
    state.save(checkout, CheckoutView(frame="open"))
"""


@pytest.fixture
def home(tmp_path: Path) -> LuxHome:
    return LuxHome(tmp_path / ".punt-labs" / "lux")


def test_a_checkout_never_saved_is_closed_and_empty(home: LuxHome) -> None:
    assert BrowserState(home).view(Path("/repo")) == CheckoutView()


def test_a_view_survives_a_restart(home: LuxHome) -> None:
    view = CheckoutView(
        History().visit("a.md").visit("b.md").back(), frozenset({"docs"}), frame="open"
    )
    BrowserState(home).save(Path("/repo"), view)
    assert BrowserState(home).view(Path("/repo")) == view


@pytest.mark.parametrize(
    "damage",
    [
        b"{",
        b"[]",
        b"\xff\xfe",
        b'{"version": 2, "checkouts": {}}',
        b"[" * 100_000,
    ],
    ids=["cut-off", "not-an-object", "not-utf8", "newer-version", "too-deep"],
)
def test_a_damaged_file_is_set_aside_and_logged(
    home: LuxHome, caplog: pytest.LogCaptureFixture, damage: bytes
) -> None:
    state = BrowserState(home)
    state.save(Path("/repo"), CheckoutView(frame="open"))
    state.path.write_bytes(damage)
    with caplog.at_level(logging.WARNING):
        assert state.view(Path("/repo")) == CheckoutView()
    (aside,) = state.path.parent.glob("files.json.damaged-*")
    assert aside.read_bytes() == damage
    assert str(aside) in caplog.text
    state.save(Path("/repo"), CheckoutView(frame="open"))
    assert state.view(Path("/repo")).is_open


def test_a_read_that_fails_for_now_leaves_the_file_alone(
    home: LuxHome, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = BrowserState(home)
    state.save(Path("/repo"), CheckoutView(frame="open"))
    saved = state.path.read_bytes()

    def fail(*_args: object, **_kwargs: object) -> str:
        raise OSError(errno.EMFILE, "Too many open files")

    with monkeypatch.context() as patched:
        patched.setattr(Path, "read_text", fail)
        with pytest.raises(OSError, match="Too many open files"):
            state.view(Path("/repo"))
        with pytest.raises(OSError, match="Too many open files"):
            state.save(Path("/other"), CheckoutView())
    assert state.path.read_bytes() == saved
    assert not list(home.root.glob("*.damaged-*"))


@pytest.mark.parametrize("entry", [{"history": [1]}, "nonsense"])
def test_one_bad_checkout_does_not_reset_the_others(
    home: LuxHome, caplog: pytest.LogCaptureFixture, entry: object
) -> None:
    state = BrowserState(home)
    state.save(Path("/good"), CheckoutView(frame="open"))
    document = json.loads(state.path.read_text())
    document["checkouts"]["/bad"] = entry
    state.path.write_text(json.dumps(document))
    damaged = state.path.read_bytes()
    with caplog.at_level(logging.DEBUG):
        assert state.view(Path("/good")).is_open
    (aside,) = home.root.glob("files.json.damaged-*")
    assert aside.read_bytes() == damaged
    assert "/bad" in caplog.text
    assert state.view(Path("/bad")) == CheckoutView()
    assert state.view(Path("/good")).is_open
    assert len(list(home.root.glob("files.json.damaged-*"))) == 1


def test_two_writers_lose_nothing(home: LuxHome) -> None:
    writers = [
        subprocess.Popen([sys.executable, "-c", _WRITER, str(home.root), name])
        for name in ("one", "two")
    ]
    assert [writer.wait(timeout=60) for writer in writers] == [0, 0]
    state = BrowserState(home)
    assert all(
        state.view(Path(f"/repo/{name}-{number}")).is_open
        for name in ("one", "two")
        for number in range(40)
    )
    assert not list(home.root.glob("*.damaged-*"))
