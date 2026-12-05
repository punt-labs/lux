"""A caller-facing exception must say how it is answered."""

from __future__ import annotations

import pytest

from punt_lux.wire.stream.coded_failure import CodedFailure


def test_a_subclass_that_omits_failure_cannot_be_defined() -> None:
    with pytest.raises(TypeError, match="failure"):
        type("ForgetfulError", (Exception, CodedFailure), {})


def test_a_subclass_that_states_failure_is_defined_and_answers() -> None:
    class DeclaredError(Exception, CodedFailure):
        @property
        def failure(self) -> tuple[str, bool]:  # type: ignore[override]
            return "rejected", False

    assert DeclaredError().failure == ("rejected", False)
