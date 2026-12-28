"""KeyClaims: what the Display consumed this frame."""

from __future__ import annotations

from punt_lux.display.keys.chord import Chord
from punt_lux.display.keys.key_claims import KeyClaims


def test_nothing_is_claimed_at_first() -> None:
    assert not KeyClaims().any_claimed


def test_a_claimed_chord_is_claimed_and_another_is_not() -> None:
    claims = KeyClaims()
    claims.claim(Chord.lux("W"))
    assert claims.is_claimed(Chord.lux("W"))
    assert not claims.is_claimed(Chord.lux("J"))


def test_begin_frame_forgets_claims() -> None:
    claims = KeyClaims()
    claims.claim(Chord.lux("W"))
    claims.begin_frame()
    assert not claims.any_claimed


def test_a_panel_reading_keys_claims_none_and_lasts_one_frame() -> None:
    claims = KeyClaims()

    claims.leave_to_panel()

    assert (claims.is_panel_read, claims.any_claimed) == (True, False)
    claims.begin_frame()
    assert not claims.is_panel_read
