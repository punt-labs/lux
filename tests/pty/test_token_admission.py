"""A request without a token is not remembered, whatever the launch does."""

from __future__ import annotations

from punt_lux.pty.token_admission import NoAdmission


def test_no_admission_remembers_nothing_and_never_fails() -> None:
    admission = NoAdmission()
    admission.forked(123)
    admission.bind({"session": "t0.1"})
    admission.rollback()
