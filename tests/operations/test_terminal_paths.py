"""One click's way to Files: the full path it sends, and each refusal's words."""

from __future__ import annotations

import logging
from unittest.mock import Mock

import pytest

from punt_lux.hub.path_clicks import PathClick
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.terminal_paths import TerminalPathOpening
from punt_lux.wire.model.ids import ElementId, SceneId
from punt_lux.wire.operations.common import OpError, OpErrorCode
from punt_lux.wire.operations.files_results import FilesOpened
from punt_lux.wire.operations.service_results import RelayReply


def _click(path: str) -> PathClick:
    return PathClick(SceneId("s"), ElementId("t"), "sess-1", path)


def _rig(folder: object = None, files: object = None) -> tuple[Mock, Mock]:
    services, notices = Mock(), Mock()
    services.relay.return_value = folder or RelayReply(
        payload={"folder": "/srv/app", "problem": ""}
    )
    services.open_files.return_value = files or FilesOpened.model_construct()
    notices.owner.return_value = ConnectionId("owner-1")
    return services, notices


def _said(services: Mock, notices: Mock, path: str = "src/a.py:3") -> list[str]:
    TerminalPathOpening(services, notices).open(_click(path))
    return [call.args[1] for call in notices.say.call_args_list]


def test_a_relative_path_is_joined_to_the_programs_folder() -> None:
    services, notices = _rig()
    assert _said(services, notices) == []
    request = services.open_files.call_args.args[0]
    assert request.path == "/srv/app/src/a.py:3"


def test_files_is_asked_as_the_owner_from_that_terminal() -> None:
    services, notices = _rig()
    _said(services, notices)
    scope = services.open_files.call_args.kwargs["scope"]
    assert (scope.connection_id, scope.origin.session) == ("owner-1", "sess-1")


@pytest.mark.parametrize("path", ["/etc/hosts", "~/notes.md", "~sam/notes.md"])
def test_a_full_path_needs_no_folder(path: str) -> None:
    services, notices = _rig()
    _said(services, notices, path)
    services.relay.assert_not_called()
    assert services.open_files.call_args.args[0].path == path


def test_an_earlier_message_comes_down_first() -> None:
    services, notices = _rig()
    _said(services, notices)
    notices.clear.assert_called_once()


@pytest.mark.parametrize(
    ("error", "words"),
    [
        (("not_found", "Not opened: /x does not exist."), "That path is not there"),
        (
            ("not_found", "Files does not serve the operation open"),
            "Files could not open that",
        ),
        (("provider_unavailable", "r"), "Files is not running"),
        (("timeout", "r"), "Files is slow; it may still open"),
        (("rejected", "provider busy: files"), "Files is busy; click again"),
        (
            ("rejected", "Not opened: /srv/app/.env is private"),
            "Files could not open that",
        ),
        (("invalid_request", "bad path /srv/app/x"), "Files could not open that"),
    ],
)
def test_each_files_refusal_has_its_words(
    error: tuple[OpErrorCode, str], words: str
) -> None:
    code, reason = error
    services, notices = _rig(files=OpError(code=code, reason=reason))
    assert _said(services, notices) == [words]


@pytest.mark.parametrize(
    ("problem", "words"),
    [
        ("tmux", "Inside tmux only full paths open"),
        ("deleted", "That program's folder is gone"),
        ("unreadable", "Can't tell which folder that is"),
        ("ended", "This terminal's program has ended: full paths only"),
    ],
)
def test_each_folder_problem_has_its_words(problem: str, words: str) -> None:
    reply = RelayReply(payload={"folder": "", "problem": problem})
    services, notices = _rig(folder=reply)
    assert _said(services, notices) == [words]
    services.open_files.assert_not_called()


@pytest.mark.parametrize(
    ("folder", "words"),
    [
        (
            OpError(code="not_found", reason="r"),
            "Restart the terminal service to open this",
        ),
        (
            OpError(code="provider_unavailable", reason="r"),
            "Can't reach the terminal service",
        ),
        (
            OpError(code="timeout", reason="r"),
            "The terminal service is slow; click again",
        ),
        (
            OpError(code="rejected", reason="provider busy: terminal"),
            "The terminal service is busy; click again",
        ),
        (
            OpError(code="fault", reason="r", retryable=True),
            "The terminal service did not answer; click again",
        ),
        (
            OpError(code="provider_lost", reason="r"),
            "The terminal service did not answer; click again",
        ),
        (
            OpError(code="fault", reason="r"),
            "Can't tell which folder that is",
        ),
        (RelayReply(payload={"folder": "rel"}), "Can't tell which folder that is"),
    ],
)
def test_a_terminal_service_that_cannot_answer(folder: object, words: str) -> None:
    services, notices = _rig(folder=folder)
    assert _said(services, notices) == [words]


def test_a_refused_path_is_not_logged_above_debug(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    error = OpError(code="not_found", reason="Not opened: /srv/app/secret.py")
    services, notices = _rig(files=error)
    _said(services, notices, "secret.py")
    assert "secret" not in caplog.text
    assert "not_found" in caplog.text


def test_a_terminal_with_no_owner_opens_nothing_and_says_so() -> None:
    services, notices = _rig()
    notices.owner.side_effect = LookupError("no owner")
    assert _said(services, notices) == ["No agent owns this terminal: nothing opened"]
    services.open_files.assert_not_called()


def test_a_click_with_no_room_is_told_so() -> None:
    services, notices = _rig()
    TerminalPathOpening(services, notices).busy(_click("a.py"))
    assert notices.say.call_args.args[1] == "Files is busy; click again"
