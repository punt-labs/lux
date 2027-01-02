"""Check the strict presence message boundary."""

import pytest

from punt_lux.wire.mesh.presence import Participant, PresenceMessage, PresenceSession

SESSION = PresenceSession("layout", "store", "a" * 64)
ENTRY = Participant("process:1", "blue")


@pytest.mark.parametrize(
    "message",
    [
        PresenceMessage(SESSION, 1, "snapshot", (ENTRY,)),
        PresenceMessage(SESSION, 2, "move", (ENTRY,)),
        PresenceMessage(SESSION, 3, "withdraw", (Participant("process:1", ""),)),
    ],
)
def test_round_trip(message: PresenceMessage) -> None:
    assert PresenceMessage.decode(message.encode()) == message
    assert PresenceMessage.from_dict(message.to_dict()) == message


@pytest.mark.parametrize(
    "bad",
    [
        {"version": True},
        {"sequence": True},
        {"sequence": 0},
        {"page": -1},
        {"pages": 0},
        {"kind": "grant"},
        {"admin": True},
        {"session": {}},
        {"participants": [ENTRY.to_dict()] * 129},
        {"participants": [{}]},
        {"participants": [ENTRY.to_dict()] * 2},
        {"kind": "withdraw"},
        {"kind": "move", "pages": 2},
        {"participants": [Participant("x", "").to_dict()]},
    ],
)
def test_reject_malformed_message(bad: dict[str, object]) -> None:
    raw = PresenceMessage(SESSION, 1, "snapshot", (ENTRY,)).to_dict()
    with pytest.raises(ValueError):
        PresenceMessage.from_dict(raw | bad)


def test_reject_oversize_and_duplicate_keys() -> None:
    payload = PresenceMessage(SESSION, 1, "snapshot", ()).encode()
    for malformed in (b"{" + b'"version":1,' + payload[1:], b" " * 262145, b"[]"):
        with pytest.raises(ValueError):
            PresenceMessage.decode(malformed)


def test_largest_page_round_trip_and_bad_identities() -> None:
    page = tuple(Participant(str(i), "a" * 253) for i in range(128))
    message = PresenceMessage(SESSION, 2**63 - 1, "snapshot", page)
    assert PresenceMessage.decode(message.encode()) == message
    with pytest.raises(ValueError):
        PresenceSession("layout", "store", "stale")
    with pytest.raises(ValueError):
        Participant("", "blue")
    with pytest.raises(ValueError):
        Participant("a", "\n")
    with pytest.raises(ValueError):
        PresenceMessage(SESSION, 1, "snapshot", page, 0, 2**63)
