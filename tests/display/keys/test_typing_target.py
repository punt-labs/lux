"""TypingTarget answers whether typing would reach a widget in the frame begun."""

from __future__ import annotations

import pytest

from punt_lux.display.keys.typing_target import TypingReach, TypingTarget
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

_OWNER = HubScopedKey(HubId.stub(), "term")


@pytest.mark.parametrize(
    ("is_app_active", "frame", "focused", "reached"),
    [
        (True, _OWNER, False, True),
        (True, HubScopedKey(HubId.stub(), "doc"), False, False),
        (True, HubScopedKey(HubId.stub(), "doc"), True, True),
        (False, _OWNER, True, False),
    ],
)
def test_it_reaches_the_focus_or_the_owner_of_the_active_window(
    *, is_app_active: bool, frame: HubScopedKey, focused: bool, reached: bool
) -> None:
    target = TypingTarget()

    target.begun(TypingReach(_OWNER, is_app_active=is_app_active), frame)

    assert target.reaches(focused=focused) is reached


def test_before_a_frame_begins_only_the_focus_reaches() -> None:
    assert TypingTarget().reaches(focused=True)
    assert not TypingTarget().reaches(focused=False)


def test_the_display_shares_one_record() -> None:
    assert TypingTarget.shared() is TypingTarget.shared()
