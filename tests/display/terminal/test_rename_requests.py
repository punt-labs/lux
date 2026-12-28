"""The names sent to the daemon, and what each asker hears back."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import PropertyMock, patch

import pytest

from punt_lux.display.connection.link_arrivals import TerminalDown
from punt_lux.display.handoff import Handoff
from punt_lux.display.terminal.attachment_requests import AttachmentRequests
from punt_lux.display.terminal.remote import RemoteSession
from punt_lux.display.terminal.remote_pool import RemotePool
from punt_lux.display.terminal.rename_requests import RenameRequests
from punt_lux.wire.stream.control_fields import ControlError
from punt_lux.wire.stream.rename_request import RenameRefused
from punt_lux.wire.stream.replies import ReplyCodec, SuccessReply
from tests.display.connection.connection_harness import HUB

if TYPE_CHECKING:
    from punt_lux.wire.stream.frames import Frame
    from punt_lux.wire.stream.rename_request import RenameAnswer


def test_a_lost_daemon_answers_each_rename_still_waiting_once() -> None:
    sent: list[Frame] = []
    heard: list[RenameAnswer] = []
    renames = RenameRequests(sent.append)
    renames.send(7, "s1", "Deploys", heard.append)

    renames.abandon()
    renames.abandon()

    assert len(sent) == 1
    assert [type(answer) for answer in heard] == [RenameRefused]


def test_a_rename_with_no_daemon_is_refused_and_not_sent() -> None:
    heard: list[RenameAnswer] = []
    handoff = Handoff.detached()
    pool = RemotePool(handoff, HUB)

    with patch.object(RenameRequests, "send") as send:
        pool.rename("s1", "Deploys", heard.append)

    send.assert_not_called()
    assert heard == [
        RenameRefused("cannot reach the terminal service; try again", retryable=True)
    ]


def test_a_connection_that_drops_after_return_refuses_the_rename_as_lost() -> None:
    heard: list[RenameAnswer] = []
    with patch.object(
        AttachmentRequests, "ready", new_callable=PropertyMock, return_value=True
    ):
        pool = RemotePool(Handoff.detached(), HUB)
        pool.wear("dark")
        pool.rename("s1", "Deploys", heard.append)

        pool.apply(TerminalDown(1, "luxd-pty went away"))

    assert heard == [
        RenameRefused(
            "lost the terminal service; the name may not have changed", retryable=True
        )
    ]


def test_a_terminal_waiting_to_connect_names_the_service_in_plain_words() -> None:
    session = RemoteSession("s1", lambda _frame: None, host="okinos")

    assert session.status.endswith(": connecting to the terminal service")


def test_a_bad_reply_leaves_the_rename_to_be_answered_as_lost() -> None:
    heard: list[RenameAnswer] = []
    renames = RenameRequests(lambda _frame: None)
    renames.send(7, "s1", "Deploys", heard.append)

    with pytest.raises(ControlError):
        renames.consume(ReplyCodec.encode(SuccessReply(7, {})))
    renames.abandon()

    assert [type(answer) for answer in heard] == [RenameRefused]
