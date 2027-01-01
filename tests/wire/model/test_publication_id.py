"""is_publication accepts exactly one shape: ``report-`` followed by
exactly 32 lowercase hex digits, matched with ``re.fullmatch``.
"""

from __future__ import annotations

import pytest

from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.publication_id import is_publication

# One complete, valid publication id: the Hub-only prefix plus 32
# lowercase hex digits.
PUBLICATION = "report-0123456789abcdef0123456789abcdef"


@pytest.mark.parametrize(
    ("frame_id", "expected"),
    [
        pytest.param(PUBLICATION, True, id="valid-lowercase-hex"),
        pytest.param("report-" + "0" * 32, True, id="all-zero-digits"),
        pytest.param("report-" + "f" * 32, True, id="all-max-digits"),
        pytest.param("report-" + "0" * 31, False, id="thirty-one-digits"),
        pytest.param("report-" + "0" * 33, False, id="thirty-three-digits"),
        pytest.param(
            "report-0123456789ABCDEF0123456789ABCDEF", False, id="uppercase-digits"
        ),
        pytest.param(
            "report-0123456789abcdef0123456789abcdeg", False, id="non-hex-digit"
        ),
        pytest.param("X" + PUBLICATION, False, id="extra-prefix-character"),
        pytest.param(PUBLICATION + "X", False, id="extra-suffix-character"),
        pytest.param(PUBLICATION + "\n", False, id="trailing-newline"),
        pytest.param(
            ConnectionScopedId.compose(ConnectionId("conn-1"), PUBLICATION),
            False,
            id="connection-scoped-store-key",
        ),
    ],
)
def test_recognition(frame_id: str, expected: bool) -> None:
    assert is_publication(frame_id) is expected
