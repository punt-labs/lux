"""``BrowserOpener`` -- a URL goes to the browser off-thread; a failure is recorded."""

from __future__ import annotations

import threading
import webbrowser
from typing import TYPE_CHECKING

import pytest

from punt_lux.display.browser_opener import BrowserOpener

if TYPE_CHECKING:
    from collections.abc import Callable

_SECRET = "token=hunter2"
_CONTEXT = "markdown:doc"


class _Browser:
    """Records the URLs handed to the desktop browser; may refuse or raise."""

    __slots__ = ("opened", "outcome")

    def __init__(self, outcome: bool | Exception = True) -> None:
        self.opened: list[str] = []
        self.outcome = outcome

    def __call__(self, url: str) -> bool:
        self.opened.append(url)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class _Errors:
    """Records what the Display's error recorder is told."""

    __slots__ = ("entries",)

    def __init__(self) -> None:
        self.entries: list[tuple[str, str, str]] = []

    def __call__(self, severity: str, message: str, context: str) -> None:
        self.entries.append((severity, message, context))


def _inline(work: Callable[[], None]) -> None:
    work()


def _refusing_start(_work: Callable[[], None]) -> None:
    msg = f"can't start new thread for {_SECRET}"
    raise RuntimeError(msg)


@pytest.mark.parametrize("url", ["http://example.com/a", "https://example.com/a?b=1"])
def test_a_url_is_handed_to_the_browser(url: str) -> None:
    browser = _Browser()
    errors = _Errors()

    BrowserOpener(browser, errors, _inline).open(url, _CONTEXT)

    assert browser.opened == [url]
    assert errors.entries == []


def test_a_browser_that_declines_is_recorded_as_an_error() -> None:
    errors = _Errors()

    BrowserOpener(_Browser(outcome=False), errors, _inline).open(
        f"https://example.com/?{_SECRET}", _CONTEXT
    )

    assert errors.entries == [("error", "could not open link in a browser", _CONTEXT)]


@pytest.mark.parametrize(
    "failure",
    [webbrowser.Error("no browser"), OSError("exec failed"), ValueError("bad url")],
    ids=["webbrowser-error", "os-error", "value-error"],
)
def test_a_browser_that_cannot_start_is_recorded_without_the_url(
    failure: Exception,
) -> None:
    errors = _Errors()

    BrowserOpener(_Browser(outcome=failure), errors, _inline).open(
        f"https://example.com/?{_SECRET}", _CONTEXT
    )

    [(severity, message, context)] = errors.entries
    assert severity == "error"
    assert type(failure).__name__ in message
    assert _SECRET not in message
    assert context == _CONTEXT


def test_a_thread_that_cannot_start_costs_the_click_not_the_caller() -> None:
    browser = _Browser()
    errors = _Errors()

    BrowserOpener(browser, errors, _refusing_start).open(
        f"https://example.com/?{_SECRET}", _CONTEXT
    )

    assert browser.opened == []
    [(severity, message, _context)] = errors.entries
    assert severity == "error"
    assert "RuntimeError" in message
    assert _SECRET not in message


def test_the_desktop_opener_runs_the_browser_call_on_a_daemon_thread() -> None:
    seen: list[threading.Thread] = []
    done = threading.Event()

    def work() -> None:
        seen.append(threading.current_thread())
        done.set()

    BrowserOpener.on_daemon_thread(work)

    assert done.wait(timeout=5.0)
    assert seen[0].daemon
    assert seen[0] is not threading.current_thread()


def test_a_detached_opener_opens_and_records_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened: list[str] = []
    monkeypatch.setattr(webbrowser, "open", opened.append)

    BrowserOpener.detached().open("https://example.com/a", _CONTEXT)

    assert opened == []
