"""Clicks take turns by terminal, and a slow terminal holds up only itself."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

from punt_lux.hub.click_queue import ClickQueue
from punt_lux.hub.path_clicks import PathClick
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model.ids import ElementId, SceneId

if TYPE_CHECKING:
    import pytest


def _click(session: str, path: str) -> PathClick:
    return PathClick(SceneId("s"), ElementId(session), session, path)


class _Provider:
    """Record what ran, holding the paths named ``held`` until released."""

    def __init__(self) -> None:
        self.ran: list[str] = []
        self.refused: list[str] = []
        self.release = threading.Event()
        self.moved = threading.Condition()

    def run(self, click: PathClick) -> None:
        if click.path.startswith("held"):
            self.release.wait(10)
        self._note(self.ran, click.path)

    def refuse(self, click: PathClick) -> None:
        self._note(self.refused, click.path)

    def saw(self, what: list[str], count: int) -> list[str]:
        with self.moved:
            self.moved.wait_for(lambda: len(what) >= count, timeout=10)
            return list(what)

    def _note(self, what: list[str], path: str) -> None:
        with self.moved:
            what.append(path)
            self.moved.notify_all()


def test_a_slow_terminal_does_not_hold_up_another() -> None:
    provider = _Provider()
    queue = ClickQueue(provider.run, provider.refuse)
    queue.open(_click("a", "held"))
    queue.open(_click("b", "quick"))
    assert provider.saw(provider.ran, 1) == ["quick"]
    provider.release.set()


def test_ten_clicks_run_the_first_and_the_newest() -> None:
    provider = _Provider()
    queue = ClickQueue(provider.run, provider.refuse)
    queue.open(_click("a", "held"))
    for path in ["one", "held", "two", "three", "three"]:
        queue.open(_click("a", path))
    provider.release.set()
    assert provider.saw(provider.ran, 2) == ["held", "three"]


def test_asking_again_for_the_one_in_flight_leaves_it_the_last() -> None:
    provider = _Provider()
    queue = ClickQueue(provider.run, provider.refuse)
    queue.open(_click("a", "held"))
    queue.open(_click("a", "other"))
    queue.open(_click("a", "held"))
    provider.release.set()
    _settle()
    assert provider.ran == ["held"]


def test_a_fifth_terminal_is_told_to_click_again() -> None:
    provider = _Provider()
    queue = ClickQueue(provider.run, provider.refuse)
    for session in "abcd":
        queue.open(_click(session, f"held-{session}"))
    queue.open(_click("e", "late"))
    assert provider.saw(provider.refused, 1) == ["late"]
    provider.release.set()


def test_a_click_that_fails_frees_its_terminal() -> None:
    provider = _Provider()

    def run(click: PathClick) -> None:
        if click.path == "bad":
            raise OSError(click.path)
        provider.run(click)

    queue = ClickQueue(run, provider.refuse)
    queue.open(_click("a", "bad"))
    queue.open(_click("a", "next"))
    assert provider.saw(provider.ran, 1) == ["next"]


def test_a_programmer_error_is_heard_and_the_terminal_keeps_its_turns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = _Provider()
    heard: list[type[BaseException]] = []

    def hear(hook: threading.ExceptHookArgs) -> None:
        heard.append(hook.exc_type)

    monkeypatch.setattr(threading, "excepthook", hear)

    def run(click: PathClick) -> None:
        if click.path == "held-bad":
            provider.release.wait(10)
            raise ProgrammerError(click.path)
        provider.run(click)

    queue = ClickQueue(run, provider.refuse)
    queue.open(_click("a", "held-bad"))
    queue.open(_click("a", "waiting"))
    provider.release.set()
    _settle()
    queue.open(_click("a", "later"))
    _settle()

    assert (provider.ran, heard) == (["waiting", "later"], [ProgrammerError])


def _settle() -> None:
    """Wait out every click thread, those a finishing one starts included."""
    while threads := [t for t in threading.enumerate() if t.name == "terminal-path"]:
        for thread in threads:
            thread.join(10)
