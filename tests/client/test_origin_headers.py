"""A ``lux`` command and the library say which terminal they run in."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import pytest

from punt_lux.client._rest_transport import _RestTransport
from punt_lux.wire.model.client_identity import ClientIdentity, ClientKind
from punt_lux.wire.model.terminal_origin import TerminalOrigin

if TYPE_CHECKING:
    from punt_lux.client.rest_transport import HttpTransport

_SESSION = "0a1b2c3d.1"
_NAMES = {"applet": "lux · repo · #1 · program"}


def _sent(kind: ClientKind) -> str:
    """Return the origin a ``kind`` client stamps on its requests."""
    client = _RestTransport(
        cast("HttpTransport", object()),
        ClientIdentity(kind=kind, name=_NAMES.get(kind, "n")),
    )
    return client.headers.get(TerminalOrigin.HEADER, "")


@pytest.fixture(autouse=True)
def _terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LUX_TERM_SESSION", _SESSION)
    monkeypatch.delenv("TMUX", raising=False)


@pytest.mark.parametrize("kind", ["cli", "mcp-session"])
def test_a_command_or_a_session_says_its_terminal(kind: ClientKind) -> None:
    assert _sent(kind) == _SESSION


@pytest.mark.parametrize("kind", ["applet", "app"])
def test_a_daemon_or_applet_says_none(kind: ClientKind) -> None:
    assert _sent(kind) == ""


def test_inside_tmux_none_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TMUX", "/tmp/tmux-1000/default,1,0")
    assert _sent("cli") == ""


def test_outside_a_lux_terminal_none_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LUX_TERM_SESSION")
    assert _sent("cli") == ""
