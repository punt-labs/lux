"""The terminal a request was sent from: what counts as one, and what is none."""

from __future__ import annotations

import pytest

from punt_lux.wire.model.terminal_origin import TerminalOrigin

_SESSION = "0a1b2c3d.1"
_MALFORMED = "not a session\r\nX-Other: 1"


def test_a_session_id_is_kept() -> None:
    origin = TerminalOrigin(_SESSION)
    assert origin
    assert origin.session == _SESSION


def test_a_malformed_id_is_refused_without_repeating_it() -> None:
    with pytest.raises(ValueError, match="not a session id") as caught:
        TerminalOrigin(_MALFORMED)
    assert _MALFORMED not in str(caught.value)


@pytest.mark.parametrize("raw", [None, 7, "", _MALFORMED, "${LUX_TERM_SESSION:-}"])
def test_anything_else_parses_as_none(raw: object) -> None:
    assert TerminalOrigin.parse(raw) == TerminalOrigin.none()


def test_the_environment_names_the_terminal() -> None:
    origin = TerminalOrigin.from_environment({"LUX_TERM_SESSION": _SESSION})
    assert origin.session == _SESSION


def test_inside_tmux_the_environment_names_none() -> None:
    environ = {"LUX_TERM_SESSION": _SESSION, "TMUX": "/tmp/tmux-1000/default,1,0"}
    assert not TerminalOrigin.from_environment(environ)


def test_headers_carry_an_origin_across() -> None:
    origin = TerminalOrigin(_SESSION)
    assert TerminalOrigin.from_headers(origin.to_headers()) == origin


@pytest.mark.parametrize(("pane", "kept"), [("", True), ("  ", True), ("%7", False)])
def test_a_tmux_pane_in_the_headers_means_none(pane: str, *, kept: bool) -> None:
    headers = {
        TerminalOrigin.HEADER: _SESSION,
        TerminalOrigin.TMUX_HEADER: pane,
    }
    assert bool(TerminalOrigin.from_headers(headers)) is kept


def test_none_declares_nothing() -> None:
    assert TerminalOrigin.none().to_headers() == {}


def test_equal_origins_hash_alike() -> None:
    assert len({TerminalOrigin(_SESSION), TerminalOrigin.parse(_SESSION)}) == 1
    assert TerminalOrigin(_SESSION) != TerminalOrigin.none()


def test_the_repr_hides_the_id() -> None:
    assert _SESSION not in repr(TerminalOrigin(_SESSION))
