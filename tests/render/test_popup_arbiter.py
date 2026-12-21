"""PopupArbiter refuses to re-open a popup whose own dismissal it just reported."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from punt_lux.display.renderers.imgui.popup_arbiter import PopupArbiter
from punt_lux.display.replica.popup_ledger import PopupLedger, PopupState
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId

_SCENE = HubScopedKey(HubId("hub.example.com", 1), "s1")


def test_a_popup_dismissed_inside_admit_does_not_reopen_in_the_same_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    imgui = MagicMock()
    imgui.get_current_context.return_value = SimpleNamespace(
        open_popup_stack=[],  # nothing open: the shown popup is gone from the stack
        begin_popup_stack=[],
    )
    imgui.get_id.return_value = 99  # the popup now lands under another native id
    monkeypatch.setattr("punt_lux.display.renderers.imgui.popup_arbiter.imgui", imgui)
    monkeypatch.setattr("punt_lux.display.live_context.imgui", imgui)
    ledger = PopupLedger()
    arbiter = PopupArbiter(ledger)
    arbiter.enter_scene(_SCENE)
    slot = ledger.slot(_SCENE, "m")
    slot.show(0, 7, 0, lambda _scene: None, 1)

    admitted = arbiter.admit(
        "m",
        "Title###m",
        is_shown=True,
        generation=1,
        report=lambda _scene: None,
    )

    assert not admitted
    imgui.open_popup.assert_not_called()
    assert slot.state is PopupState.CLOSING


def test_no_scene_is_being_painted_before_one_is_entered() -> None:
    with pytest.raises(ProgrammerError, match="no scene"):
        _ = PopupArbiter(PopupLedger()).scene


def test_the_scene_is_the_one_entered() -> None:
    arbiter = PopupArbiter(PopupLedger())
    arbiter.enter_scene(_SCENE)
    assert arbiter.scene == _SCENE


def test_leaving_a_scene_leaves_no_scene_being_painted() -> None:
    arbiter = PopupArbiter(PopupLedger())
    arbiter.enter_scene(_SCENE)
    arbiter.leave_scene()
    with pytest.raises(ProgrammerError, match="no scene"):
        _ = arbiter.scene
