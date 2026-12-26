"""Which of a session's names shows, and how two alike are numbered."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from punt_lux.pty.session_labels import SessionLabels
from punt_lux.pty.session_name import SessionName
from punt_lux.pty.session_refusal import SessionRejectedError


@dataclass
class Held:
    """A session id and its name, as the labels hold them."""

    name: str
    naming: SessionName


def _claim(labels: SessionLabels, session: str, naming: SessionName) -> Held:
    held = Held(session, naming)
    labels.claim(held)
    return held


def _shell(labels: SessionLabels, session: str) -> Held:
    return _claim(labels, session, SessionName(labels.unique("")))


def test_a_shell_shows_its_default_until_a_program_is_followed() -> None:
    labels = SessionLabels()
    shell = _shell(labels, "a")
    assert shell.naming.label == "Terminal 1"
    assert labels.follow("a", "vim")
    assert shell.naming.label == "vim"
    assert labels.follow("a", "")
    assert shell.naming.label == "Terminal 1"


def test_following_the_same_program_again_changes_nothing() -> None:
    labels = SessionLabels()
    _shell(labels, "a")
    labels.follow("a", "vim")
    assert not labels.follow("a", "vim")


def test_a_second_and_third_alike_take_the_lowest_free_number() -> None:
    labels = SessionLabels()
    shells = [_shell(labels, session) for session in "abc"]
    for session in "abc":
        labels.follow(session, "vim")
    assert [s.naming.label for s in shells] == ["vim", "vim (2)", "vim (3)"]
    labels.follow("a", "")
    assert shells[2].naming.label == "vim (3)"  # kept while its base holds
    labels.follow("a", "vim")
    assert shells[0].naming.label == "vim"


def test_a_released_session_frees_its_number() -> None:
    labels = SessionLabels()
    shells = [_shell(labels, session) for session in "ab"]
    labels.follow("a", "vim")
    labels.release("a")
    labels.follow("b", "vim")
    assert shells[1].naming.label == "vim"


def test_a_terminal_number_stays_reserved_while_another_name_shows() -> None:
    labels = SessionLabels()
    _shell(labels, "a")
    labels.follow("a", "vim")
    assert labels.unique("") == "Terminal 2"
    with pytest.raises(SessionRejectedError):
        labels.unique("Terminal 1")


def test_a_followed_name_that_matches_a_reserved_one_is_numbered() -> None:
    labels = SessionLabels()
    _shell(labels, "a")
    second = _shell(labels, "b")
    labels.follow("b", "Terminal 1")
    assert second.naming.label == "Terminal 1 (2)"


def test_a_followed_name_never_blocks_a_requested_one() -> None:
    labels = SessionLabels()
    follower = _shell(labels, "a")
    labels.follow("a", "vim")
    asked = _claim(labels, "b", SessionName.given(labels.unique("vim")))
    assert asked.naming.label == "vim"
    assert follower.naming.label == "vim (2)"


def test_a_launcher_keeps_its_name() -> None:
    labels = SessionLabels()
    held = _claim(labels, "a", SessionName.launched(labels.unique("", "htop")))
    assert not held.naming.follows
    assert not labels.follow("a", "vim")
    assert held.naming.label == "htop"


def test_a_typed_name_beats_every_other() -> None:
    for naming in (SessionName("Terminal 1"), SessionName.launched("htop")):
        naming.follow("vim")
        naming.type_as("mine")
        assert (naming.label, naming.follows) == ("mine", False)


def test_a_long_followed_name_is_cut_so_that_its_number_fits() -> None:
    labels = SessionLabels()
    first, second = _shell(labels, "a"), _shell(labels, "b")
    labels.follow("a", "x" * 64)
    labels.follow("b", "x" * 64)
    assert first.naming.label == "x" * 64
    assert second.naming.label == "x" * 60 + " (2)"
